"""Live account data sourced directly from the configured exchange.

All values exposed to the dashboard (equity, balances, positions, fills,
realized PnL, win rate and fees) come from the exchange account API, never
from locally simulated records.
"""

import copy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from exchange.config_manager import (
    get_cached_exchange_from_config,
    market_type_from_config,
)
from exchange.base import MarketType
from exchange.errors import describe_exchange_error
from utils.logger import logger

CACHE_TTL_SECONDS = 10.0
_FILLS_LIMIT = 100
_BILLS_LIMIT = 100
_BILLS_MAX_PAGES = 5
_HISTORY_LIMIT = 100

_CACHE: Dict[str, tuple[float, dict]] = {}
_LAST_GOOD: Dict[str, dict] = {}
_CONTRACT_SIZE_CACHE: Dict[str, float] = {}
_CONTRACT_SIZE_TTL = 3600.0
_CONTRACT_SIZE_TS: Dict[str, float] = {}
_CACHE_LOCK = threading.RLock()
_RETRY_DELAY_SECONDS = 1.5


_CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "account_snapshot_cache.json"


class AccountSnapshotError(Exception):
    """Raised when live account data cannot be read from the exchange."""


def _read_disk_snapshot(key: str) -> Optional[dict]:
    try:
        if not _CACHE_FILE.exists():
            return None
        payload = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        entry = payload.get(key) if isinstance(payload, dict) else None
        if isinstance(entry, dict):
            return entry
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Failed to read account snapshot cache: {e}")
    return None


def _write_disk_snapshot(key: str, snapshot: dict) -> None:
    try:
        payload = {}
        if _CACHE_FILE.exists():
            try:
                existing = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
                if isinstance(existing, dict):
                    payload = existing
            except Exception:
                payload = {}
        payload[key] = snapshot
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8",
        )
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Failed to write account snapshot cache: {e}")


def clear_account_cache(config_id: Optional[str] = None) -> None:
    with _CACHE_LOCK:
        if config_id:
            _CACHE.pop(config_id, None)
            _LAST_GOOD.pop(config_id, None)
        else:
            _CACHE.clear()
            _LAST_GOOD.clear()


def reset_account_credentials_cache(config_id: str) -> None:
    """Drop cached exchange clients after a transport failure."""
    try:
        from exchange.config_manager import _invalidate_connector_cache
        _invalidate_connector_cache(config_id)
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"Failed to reset connector cache for {config_id}: {e}")


def _float(value: Any, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _iso_from_ms(value: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(int(value) / 1000).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _account_totals(raw_balance: dict) -> tuple[float, float, float]:
    """Extract total equity, available balance and unrealized PnL.

    OKX reports the full account equity (including spot holdings valued in
    USD) as ``totalEq``; other exchanges fall back to the USDT total.
    """
    total_equity = None
    unrealized_pnl = 0.0

    info = raw_balance.get("info")
    data = info.get("data") if isinstance(info, dict) else None
    if isinstance(data, list) and data and isinstance(data[0], dict):
        account = data[0]
        if account.get("totalEq") not in (None, ""):
            total_equity = _float(account.get("totalEq"))
        details = account.get("details") or []
        if isinstance(details, list):
            unrealized_pnl = sum(
                _float(item.get("upl"))
                for item in details
                if isinstance(item, dict)
            )

    if total_equity is None or total_equity <= 0:
        total = raw_balance.get("total")
        if isinstance(total, dict):
            total_equity = _float(total.get("USDT"))

    free = raw_balance.get("free")
    available = _float(free.get("USDT")) if isinstance(free, dict) else 0.0

    return total_equity, available, unrealized_pnl


def _parse_positions(
    exchange: Any,
    raw_positions: list,
    trade_orders: Dict[str, str],
    total_equity: float,
    backfill_orders: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    positions: List[Dict[str, Any]] = []
    for p in raw_positions or []:
        contracts = _float(p.get("contracts"))
        if contracts <= 0:
            continue
        symbol = p.get("symbol") or ""
        contract_size = _float(p.get("contractSize")) or 1.0
        size = contracts * contract_size
        mark_price = _float(p.get("markPrice"))
        entry_price = _float(p.get("entryPrice"))
        unrealized = _float(p.get("unrealizedPnl"))
        info = p.get("info") if isinstance(p.get("info"), dict) else {}
        trade_id = str(info.get("tradeId") or "")
        order_id = trade_orders.get(trade_id)
        if not order_id:
            last_fill = str(info.get("lastFillTradeId") or "")
            if last_fill:
                order_id = trade_orders.get(last_fill)
        if not order_id:
            pos_id = info.get("posId") or p.get("id")
            order_id = str(pos_id) if pos_id else None
        opened_at = p.get("datetime") or _iso_from_ms(p.get("timestamp"))
        if backfill_orders and symbol in backfill_orders:
            fallback = backfill_orders[symbol]
            order_id = order_id or fallback.get("order_id")
            opened_at = opened_at or fallback.get("opened_at")
        position_value = mark_price * size
        entry_value = entry_price * size
        pnl_pct = p.get("percentage")
        if pnl_pct is None:
            pnl_pct = (unrealized / entry_value * 100) if entry_value > 0 else 0.0
        positions.append({
            "symbol": symbol,
            "side": p.get("side") or "",
            "size": size,
            "entry_price": entry_price,
            "mark_price": mark_price,
            "unrealized_pnl": unrealized,
            "unrealized_pnl_pct": _float(pnl_pct),
            "position_value": position_value,
            "allocation_pct": (
                position_value / total_equity * 100 if total_equity > 0 else 0.0
            ),
            "leverage": int(_float(p.get("leverage"), 1) or 1),
            "order_id": order_id,
            "opened_at": opened_at,
        })
    return positions


def _bill_trade_maps(bills: List[dict]) -> tuple[Dict[str, float], Dict[str, float], Dict[str, float], Dict[str, str]]:
    """Aggregate OKX bills by trade/order id.

    Returns gross pnl by trade, gross pnl by order, fee by trade (OKX stores
    fees as negative values) and the bill sub-type by trade.
    """
    pnl_by_trade: Dict[str, float] = {}
    pnl_by_order: Dict[str, float] = {}
    fee_by_trade: Dict[str, float] = {}
    sub_type_by_trade: Dict[str, str] = {}
    for bill in bills:
        pnl_value = _float(bill.get("pnl"))
        fee_value = _float(bill.get("fee"))
        trade_id = str(bill.get("tradeId") or "")
        if trade_id and trade_id != "0":
            pnl_by_trade[trade_id] = pnl_by_trade.get(trade_id, 0.0) + pnl_value
            fee_by_trade[trade_id] = fee_by_trade.get(trade_id, 0.0) + fee_value
            if bill.get("subType") not in (None, ""):
                sub_type_by_trade[trade_id] = str(bill.get("subType"))
        order_id = str(bill.get("ordId") or "")
        if order_id:
            pnl_by_order[order_id] = pnl_by_order.get(order_id, 0.0) + pnl_value
    return pnl_by_trade, pnl_by_order, fee_by_trade, sub_type_by_trade


def _allocate_okx_trade_fees(
    raw_fills: list,
    bills: List[dict],
    contract_sizes: Dict[str, float],
    exchange: Any,
) -> tuple[Dict[str, Dict[str, Any]], float]:
    """Compute net PnL per OKX fill, deducting entry and exit fees.

    OKX bill ``pnl`` is gross; opening-leg fees are charged on a separate bill.
    Fills are walked chronologically and opening-leg fees are matched FIFO to
    closing fills of the same instrument so each closing trade shows a true
    net PnL (gross - entry fee - exit fee). Returns the per-fill breakdown and
    the total entry fee still attached to open positions.
    """
    pnl_by_trade, _, _, sub_type_by_trade = _bill_trade_maps(bills)
    ordered = sorted(
        (fill for fill in (raw_fills or []) if isinstance(fill, dict)),
        key=lambda fill: _float(fill.get("ts")),
    )
    open_lots: Dict[str, List[Dict[str, float]]] = {}
    result: Dict[str, Dict[str, Any]] = {}
    for fill in ordered:
        inst_id = str(fill.get("instId") or "")
        trade_id = str(fill.get("tradeId") or "")
        if not trade_id:
            continue
        raw_amount = _float(fill.get("fillSz"))
        is_contract = inst_id.endswith("-SWAP") or inst_id.endswith("-FUTURES")
        contract_size = (
            _okx_instrument_contract_size(exchange, inst_id, contract_sizes)
            if is_contract else 1.0
        )
        base_amount = raw_amount * contract_size
        fill_fee = abs(_float(fill.get("fee")))
        gross = pnl_by_trade.get(trade_id)
        sub_type = sub_type_by_trade.get(trade_id, "")
        is_close = sub_type == "2" or (gross is not None and gross != 0)
        if is_close:
            lots = open_lots.setdefault(inst_id, [])
            remaining = base_amount
            entry_fee = 0.0
            while remaining > 1e-12 and lots:
                lot = lots[0]
                take = min(remaining, lot["remaining"])
                share = lot["fee"] * (take / lot["remaining"]) if lot["remaining"] > 0 else 0.0
                lot["remaining"] -= take
                lot["fee"] -= share
                remaining -= take
                entry_fee += share
                if lot["remaining"] <= 1e-12:
                    lots.pop(0)
            total_fee = entry_fee + fill_fee
            net_pnl = (gross - total_fee) if gross is not None else None
            result[trade_id] = {
                "pnl": net_pnl,
                "fee": total_fee,
                "entry_fee": entry_fee,
                "fill_fee": fill_fee,
                "is_close": True,
            }
        else:
            open_lots.setdefault(inst_id, []).append({
                "remaining": base_amount,
                "fee": fill_fee,
            })
            result[trade_id] = {
                "pnl": 0.0 if gross is not None else None,
                "fee": fill_fee,
                "entry_fee": 0.0,
                "fill_fee": fill_fee,
                "is_close": False,
            }
    open_fees = sum(
        lot["fee"]
        for lots in open_lots.values()
        for lot in lots
        if lot["fee"] > 0
    )
    return result, open_fees


def _normalize_trades(
    exchange: Any,
    fills: list,
    bills: List[dict],
    cfg: dict,
) -> List[Dict[str, Any]]:
    pnl_by_trade, pnl_by_order, _, sub_type_by_trade = _bill_trade_maps(bills)

    mode = "sandbox" if cfg.get("sandbox") else "live"
    exchange_id = cfg.get("exchange_id") or "okx"
    config_id = cfg.get("id")
    trades: List[Dict[str, Any]] = []
    for fill in fills or []:
        trade_id = str(fill.get("id") or "")
        symbol = fill.get("symbol") or ""
        market = None
        try:
            market = exchange.market(symbol) if symbol else None
        except Exception:
            market = None
        is_contract = bool(market and market.get("contract"))
        contract_size = _float(market.get("contractSize"), 1.0) if is_contract else 1.0
        if contract_size <= 0:
            contract_size = 1.0
        raw_amount = _float(fill.get("amount"))
        if is_contract:
            base_amount = raw_amount * contract_size
            contracts = raw_amount
        else:
            base_amount = raw_amount
            contracts = None
        price = _float(fill.get("price"))
        cost = _float(fill.get("cost"))
        fee_obj = fill.get("fee") if isinstance(fill.get("fee"), dict) else {}
        fee = abs(_float(fee_obj.get("cost")))
        pnl = pnl_by_trade.get(trade_id)
        if pnl is None:
            order_id = str(fill.get("order") or "")
            if order_id in pnl_by_order:
                pnl = pnl_by_order[order_id]
        if pnl is not None and pnl != 0:
            # OKX bill ``pnl`` is gross; deduct the fee for this fill.
            pnl = pnl - fee
        pnl_pct = (pnl / cost * 100) if pnl is not None and cost > 0 else None
        is_close = (
            sub_type_by_trade.get(trade_id) == "2"
            or (pnl is not None and pnl != 0)
        )
        trades.append({
            "id": trade_id,
            "order_id": fill.get("order") or "",
            "time": fill.get("datetime") or _iso_from_ms(fill.get("timestamp")) or "",
            "side": fill.get("side") or "",
            "symbol": symbol,
            "exchange": exchange_id,
            "price": price,
            "amount": base_amount,
            "contracts": contracts,
            "cost": cost,
            "fee": fee,
            "status": "filled",
            "reason": "",
            "config_id": config_id,
            "mode": mode,
            "action": "close" if is_close else "open",
            "pnl": pnl,
            "pnl_pct": pnl_pct,
        })
    trades.sort(key=lambda item: item.get("time") or "", reverse=True)
    return trades


def _closed_trade_stats(
    bills: List[dict],
    raw_positions_history: list,
    is_derivative: bool,
) -> tuple[int, float, int, int]:
    if is_derivative and raw_positions_history:
        records = raw_positions_history
        realized_total = 0.0
        wins = 0
        losses = 0
        for record in records:
            # OKX positions-history realizedPnl already includes fee and
            # funding costs (realizedPnl = pnl + fee + fundingFee + ...).
            realized = _float(record.get("realizedPnl"))
            if realized == 0:
                realized = _float(record.get("pnl")) + _float(record.get("fee"))
            realized_total += realized
            if realized > 0:
                wins += 1
            elif realized < 0:
                losses += 1
        return len(records), realized_total, wins, losses

    # Spot accounts have no position history; derive closed trades from bills.
    # OKX bills store gross pnl and fee separately (fee is negative), so net
    # PnL = pnl + fee. Opening-leg fees (pnl == 0) are trade costs too and
    # reduce the realized total.
    closed_values = []
    opening_fees = 0.0
    for bill in bills:
        pnl = _float(bill.get("pnl"))
        fee = _float(bill.get("fee"))
        if bill.get("pnl") not in (None, "") and pnl != 0:
            closed_values.append(pnl + fee)
        elif str(bill.get("type")) == "2":
            opening_fees += fee
    wins = sum(1 for value in closed_values if value > 0)
    losses = sum(1 for value in closed_values if value < 0)
    return len(closed_values), sum(closed_values) + opening_fees, wins, losses


def _today_pnl(bills: List[dict]) -> float:
    today = datetime.now().date()
    total = 0.0
    for bill in bills:
        ts = bill.get("ts")
        if ts in (None, ""):
            continue
        try:
            bill_date = datetime.fromtimestamp(int(ts) / 1000).date()
        except (TypeError, ValueError, OSError):
            continue
        if bill_date != today:
            continue
        currency = str(bill.get("ccy") or "USDT")
        if currency != "USDT":
            continue
        total += _float(bill.get("balChg"))
    return total


def _fetch_bills(exchange: Any) -> List[dict]:
    """Fetch recent account bills, paging back when the latest page is full."""
    all_bills: List[dict] = []
    seen: set[str] = set()
    after: Optional[str] = None
    for _ in range(_BILLS_MAX_PAGES):
        params: Dict[str, str] = {"limit": str(_BILLS_LIMIT)}
        if after:
            params["after"] = after
        response = exchange.privateGetAccountBills(params) or {}
        page = response.get("data") or []
        added = 0
        for bill in page:
            bill_id = str(bill.get("billId") or "")
            if bill_id and bill_id in seen:
                continue
            if bill_id:
                seen.add(bill_id)
            all_bills.append(bill)
            added += 1
        if len(page) < _BILLS_LIMIT or added == 0 or not page:
            break
        after = str(page[-1].get("billId") or "")
        if not after:
            break
    return all_bills


def _cache_key(cfg: dict) -> str:
    config_id = cfg.get("id") or cfg.get("exchange_id") or "default"
    return f"{config_id}:{cfg.get('updated_at') or ''}"


def _okx_symbol_from_inst_id(inst_id: str) -> str:
    parts = (inst_id or "").split("-")
    if len(parts) == 3 and parts[2] in ("SWAP", "FUTURES"):
        return f"{parts[0]}/{parts[1]}:{parts[1]}"
    if len(parts) == 2:
        return f"{parts[0]}/{parts[1]}"
    return inst_id


def _okx_instrument_types(cfg: dict) -> str:
    market_type = market_type_from_config(cfg)
    if market_type == MarketType.SWAP:
        return "SWAP"
    if market_type == MarketType.FUTURE:
        return "FUTURES"
    return "SPOT"


def _okx_populate_contract_sizes(exchange: Any, inst_type: str,
                                 cache: Dict[str, float]) -> None:
    now = time.time()
    if now - _CONTRACT_SIZE_TS.get(inst_type, 0) < _CONTRACT_SIZE_TTL:
        for inst_id, size in _CONTRACT_SIZE_CACHE.items():
            if inst_id.endswith(f"-{inst_type}"):
                cache[inst_id] = size
        if cache:
            return
    try:
        resp = exchange.publicGetPublicInstruments({"instType": inst_type}) or {}
        for item in resp.get("data") or []:
            inst_id = str(item.get("instId") or "")
            parsed = _float(item.get("ctVal"), 1.0)
            if inst_id and parsed > 0:
                cache[inst_id] = parsed
                _CONTRACT_SIZE_CACHE[inst_id] = parsed
        _CONTRACT_SIZE_TS[inst_type] = now
    except Exception:
        pass


def _okx_instrument_contract_size(exchange: Any, inst_id: str, cache: Dict[str, float]) -> float:
    if inst_id in cache:
        return cache[inst_id]
    if inst_id.endswith("-SWAP"):
        _okx_populate_contract_sizes(exchange, "SWAP", cache)
    if inst_id in cache:
        return cache[inst_id]
    return 1.0


def _okx_raw_snapshot(
    exchange: Any,
    cfg: dict,
    warnings: List[str],
    backfill_orders: Optional[Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    """Build the snapshot through OKX raw REST endpoints.

    Raw endpoints avoid ccxt's ``load_markets`` round trip, which matters when
    the network/proxy is flaky.
    """
    balance_resp = exchange.privateGetAccountBalance({}) or {}
    account_data = (balance_resp.get("data") or [])
    account = account_data[0] if account_data else {}
    details = account.get("details") or []
    total_equity = _float(account.get("totalEq"))
    available_balance = 0.0
    balance_unrealized = 0.0
    for item in details:
        if not isinstance(item, dict):
            continue
        currency = str(item.get("ccy") or "")
        if currency == "USDT":
            avail = item.get("availEq")
            if avail in (None, ""):
                avail = item.get("availBal")
            available_balance = _float(avail)
        balance_unrealized += _float(item.get("upl"))
    if total_equity <= 0:
        total_equity = sum(_float(item.get("eqUsd")) for item in details if isinstance(item, dict))

    inst_type = _okx_instrument_types(cfg)
    is_derivative = inst_type in ("SWAP", "FUTURES")

    bills: List[dict] = []
    raw_fills: list = []
    raw_positions: list = []
    positions_history: list = []
    open_orders_count = 0

    def fetch_bills():
        return _fetch_bills(exchange)

    def fetch_fills():
        resp = exchange.privateGetTradeFillsHistory(
            {"instType": inst_type, "limit": str(_FILLS_LIMIT)}
        ) or {}
        return resp.get("data") or []

    def fetch_positions():
        resp = exchange.privateGetAccountPositions({"instType": inst_type}) or {}
        return resp.get("data") or []

    def fetch_position_history():
        resp = exchange.privateGetAccountPositionsHistory({
            "instType": inst_type, "limit": str(_HISTORY_LIMIT),
        }) or {}
        return resp.get("data") or []

    def fetch_pending_orders():
        resp = exchange.privateGetTradeOrdersPending({"instType": inst_type}) or {}
        return len(resp.get("data") or [])

    def fetch_contract_sizes():
        if is_derivative:
            cache: Dict[str, float] = {}
            _okx_populate_contract_sizes(exchange, inst_type, cache)
            return cache
        return {}

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            "bills": pool.submit(fetch_bills),
            "fills": pool.submit(fetch_fills),
            "pending": pool.submit(fetch_pending_orders),
            "contract_sizes": pool.submit(fetch_contract_sizes),
        }
        if is_derivative:
            futures["positions"] = pool.submit(fetch_positions)
            futures["position_history"] = pool.submit(fetch_position_history)

        results: Dict[str, Any] = {}
        for name, future in futures.items():
            try:
                results[name] = future.result()
            except Exception as e:
                label = {
                    "bills": "bills",
                    "fills": "trades",
                    "positions": "positions",
                    "position_history": "position_history",
                    "pending": "open_orders",
                    "contract_sizes": "instruments",
                }.get(name, name)
                warnings.append(f"{label}: {describe_exchange_error(e)}")
        bills = results.get("bills") or []
        raw_fills = results.get("fills") or []
        raw_positions = results.get("positions") or []
        positions_history = results.get("position_history") or []
        open_orders_count = int(results.get("pending") or 0)

    pnl_by_trade: Dict[str, float] = {}
    pnl_by_order: Dict[str, float] = {}
    for bill in bills:
        pnl_value = _float(bill.get("pnl"))
        trade_id = str(bill.get("tradeId") or "")
        if trade_id and trade_id != "0":
            pnl_by_trade[trade_id] = pnl_by_trade.get(trade_id, 0.0) + pnl_value
        order_id = str(bill.get("ordId") or "")
        if order_id:
            pnl_by_order[order_id] = pnl_by_order.get(order_id, 0.0) + pnl_value

    trade_orders: Dict[str, str] = {}
    for fill in raw_fills:
        trade_id = str(fill.get("tradeId") or "")
        order_id = fill.get("ordId")
        if trade_id and order_id:
            trade_orders[trade_id] = str(order_id)
    for bill in bills:
        bill_trade_id = str(bill.get("tradeId") or "")
        bill_order_id = bill.get("ordId")
        if bill_trade_id and bill_trade_id != "0" and bill_order_id:
            trade_orders.setdefault(bill_trade_id, str(bill_order_id))

    contract_sizes: Dict[str, float] = dict(results.get("contract_sizes") or {})
    positions: List[Dict[str, Any]] = []
    for p in raw_positions:
        if not isinstance(p, dict):
            continue
        contracts = abs(_float(p.get("pos")))
        if contracts <= 0:
            continue
        inst_id = str(p.get("instId") or "")
        contract_size = _okx_instrument_contract_size(exchange, inst_id, contract_sizes)
        size = contracts * contract_size
        mark_price = _float(p.get("markPx"))
        entry_price = _float(p.get("avgPx"))
        unrealized = _float(p.get("upl"))
        raw_side = str(p.get("posSide") or "")
        raw_pos = _float(p.get("pos"))
        if raw_side in ("long", "short"):
            side = raw_side
        else:
            side = "long" if raw_pos > 0 else "short"
        last_fill_trade_id = str(p.get("tradeId") or "")
        order_id = trade_orders.get(last_fill_trade_id)
        opened_at = _iso_from_ms(p.get("cTime"))
        symbol = _okx_symbol_from_inst_id(inst_id)
        if backfill_orders and symbol in backfill_orders:
            fallback = backfill_orders[symbol]
            order_id = order_id or fallback.get("order_id")
            opened_at = opened_at or fallback.get("opened_at")
        position_value = mark_price * size
        entry_value = entry_price * size
        pnl_pct = _float(p.get("uplRatio")) * 100
        if p.get("uplRatio") in (None, "") and entry_value > 0:
            pnl_pct = unrealized / entry_value * 100
        positions.append({
            "symbol": symbol,
            "side": side,
            "size": size,
            "entry_price": entry_price,
            "mark_price": mark_price,
            "unrealized_pnl": unrealized,
            "unrealized_pnl_pct": pnl_pct,
            "position_value": position_value,
            "allocation_pct": (
                position_value / total_equity * 100 if total_equity > 0 else 0.0
            ),
            "leverage": int(_float(p.get("lever"), 1) or 1),
            "order_id": order_id,
            "opened_at": opened_at,
        })

    unrealized_pnl = (
        sum(p["unrealized_pnl"] for p in positions)
        if positions else balance_unrealized
    )

    closed_trades, realized_pnl, winning_trades, losing_trades = _closed_trade_stats(
        bills, positions_history, is_derivative,
    )
    win_rate = (winning_trades / closed_trades * 100) if closed_trades > 0 else 0.0

    open_orders = open_orders_count

    mode = "sandbox" if cfg.get("sandbox") else "live"
    exchange_id = cfg.get("exchange_id") or "okx"
    config_id = cfg.get("id")
    fee_details, open_position_fees = _allocate_okx_trade_fees(
        raw_fills, bills, contract_sizes, exchange,
    )
    total_fees = sum(
        abs(_float(fill.get("fee")))
        for fill in raw_fills
        if isinstance(fill, dict)
    )
    trades: List[Dict[str, Any]] = []
    for fill in raw_fills:
        if not isinstance(fill, dict):
            continue
        inst_id = str(fill.get("instId") or "")
        symbol = _okx_symbol_from_inst_id(inst_id)
        contract_size = 1.0
        if inst_id.endswith("-SWAP"):
            contract_size = _okx_instrument_contract_size(exchange, inst_id, contract_sizes)
        raw_amount = _float(fill.get("fillSz"))
        is_contract = inst_id.endswith("-SWAP") or inst_id.endswith("-FUTURES")
        base_amount = raw_amount * contract_size if is_contract else raw_amount
        contracts_val = raw_amount if is_contract else None
        trade_id = str(fill.get("tradeId") or "")
        order_id = str(fill.get("ordId") or "")
        fee_info = fee_details.get(trade_id, {})
        pnl = fee_info.get("pnl")
        if pnl is None:
            pnl = pnl_by_trade.get(trade_id)
            if pnl is None and order_id:
                pnl = pnl_by_order.get(order_id)
        price = _float(fill.get("fillPx"))
        cost = price * base_amount
        fill_fee = abs(_float(fill.get("fee")))
        # Closing fills report the exit fee plus the FIFO-matched entry fee.
        fee = float(fee_info.get("fee", fill_fee))
        pnl_pct = (pnl / cost * 100) if pnl is not None and cost > 0 else None
        # fee_info exists only for fills walked by the FIFO allocator; fills
        # missing from it (e.g. history beyond the bill window) fall back to
        # the gross-pnl map so closes are still flagged.
        if fee_info:
            is_close = bool(fee_info.get("is_close"))
        else:
            gross = pnl_by_trade.get(trade_id)
            is_close = gross is not None and gross != 0
        trades.append({
            "id": trade_id,
            "order_id": order_id,
            "time": _iso_from_ms(fill.get("ts")) or "",
            "side": fill.get("side") or "",
            "symbol": symbol,
            "exchange": exchange_id,
            "price": price,
            "amount": base_amount,
            "contracts": contracts_val,
            "cost": cost,
            "fee": fee,
            "status": "filled",
            "reason": "",
            "config_id": config_id,
            "mode": mode,
            "action": "close" if is_close else "open",
            "pnl": pnl,
            "pnl_pct": pnl_pct,
        })
    trades.sort(key=lambda item: item.get("time") or "", reverse=True)

    # Net PnL includes the entry fees already paid on positions still open;
    # OKX's unrealized ``upl`` is gross of those fees.
    total_pnl = realized_pnl + unrealized_pnl - open_position_fees
    initial_equity = total_equity - total_pnl
    if initial_equity <= 0:
        initial_equity = total_equity if total_equity > 0 else 0.0
    total_return_pct = (
        total_pnl / initial_equity * 100 if initial_equity > 0 else 0.0
    )
    today_pnl = _today_pnl(bills)
    today_base = total_equity - today_pnl
    today_return_pct = today_pnl / today_base * 100 if today_base > 0 else 0.0

    return {
        "fetched_at": datetime.now().isoformat(),
        "exchange": exchange_id,
        "config_id": config_id,
        "feasible": True,
        "total_equity": total_equity,
        "available_balance": available_balance,
        "initial_equity": initial_equity,
        "total_pnl": total_pnl,
        "total_return_pct": total_return_pct,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl": realized_pnl,
        "fees": total_fees,
        "open_position_fees": open_position_fees,
        "today_pnl": today_pnl,
        "today_return_pct": today_return_pct,
        "win_rate": win_rate,
        "closed_trades": closed_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "total_trades": len(trades),
        "open_orders": open_orders,
        "positions": positions,
        "trades": trades,
        "warnings": warnings,
    }


def fetch_account_snapshot(
    cfg: dict,
    force: bool = False,
    backfill_orders: Optional[Dict[str, Dict[str, Any]]] = None,
    max_cache_age: Optional[float] = None,
) -> Dict[str, Any]:
    """Read a complete account snapshot from the configured exchange.

    ``max_cache_age`` lets slower analytical views reuse a recent live
    snapshot instead of paying another exchange round trip on every request.
    """
    key = _cache_key(cfg)
    now = time.time()
    cache_ttl = CACHE_TTL_SECONDS if max_cache_age is None else float(max_cache_age)
    if not force:
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
            if cached and now - cached[0] < cache_ttl:
                snapshot = copy.deepcopy(cached[1])
                if backfill_orders:
                    for pos in snapshot.get("positions", []):
                        fallback = backfill_orders.get(pos.get("symbol") or "")
                        if fallback:
                            pos["order_id"] = pos.get("order_id") or fallback.get("order_id")
                            pos["opened_at"] = pos.get("opened_at") or fallback.get("opened_at")
                return snapshot

    exchange_id = str(cfg.get("exchange_id") or "")
    raw_warnings: List[str] = []
    if exchange_id == "okx":
        for attempt in range(2):
            try:
                raw_exchange = get_cached_exchange_from_config(cfg, load_markets=False)
                snapshot = _okx_raw_snapshot(
                    raw_exchange, cfg, raw_warnings, backfill_orders,
                )
                with _CACHE_LOCK:
                    _CACHE[key] = (now, copy.deepcopy(snapshot))
                    _LAST_GOOD[key] = copy.deepcopy(snapshot)
                _write_disk_snapshot(key, snapshot)
                return snapshot
            except Exception as e:
                raw_warnings = [describe_exchange_error(e)]
                config_id = str(cfg.get("id") or cfg.get("exchange_id") or "")
                if config_id:
                    reset_account_credentials_cache(config_id)
                if attempt == 0:
                    time.sleep(_RETRY_DELAY_SECONDS)

    exchange = None
    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            exchange = get_cached_exchange_from_config(cfg)
            raw_balance = exchange.fetch_balance()
            last_error = None
            break
        except Exception as e:
            last_error = e
            config_id = str(cfg.get("id") or cfg.get("exchange_id") or "")
            if config_id:
                reset_account_credentials_cache(config_id)
            if attempt == 0:
                time.sleep(_RETRY_DELAY_SECONDS)
    if last_error is not None:
        with _CACHE_LOCK:
            last_good = _LAST_GOOD.get(key)
        if last_good is None:
            last_good = _read_disk_snapshot(key)
        if last_good is not None:
            stale = copy.deepcopy(last_good)
            stale["warnings"] = list(stale.get("warnings") or []) + [
                f"实时账户接口暂时不可用，展示最近一次 OKX 真实快照: {describe_exchange_error(last_error)}"
            ]
            stale["stale"] = True
            return stale
        raise AccountSnapshotError(describe_exchange_error(last_error)) from last_error

    warnings: List[str] = []

    total_equity, available_balance, balance_unrealized = _account_totals(raw_balance)

    market_type = market_type_from_config(cfg)
    is_derivative = market_type in (MarketType.SWAP, MarketType.FUTURE)

    fills: list = []
    try:
        fills = exchange.fetch_my_trades(symbol=None, limit=_FILLS_LIMIT) or []
    except Exception as e:
        warnings.append(f"trades: {describe_exchange_error(e)}")

    trade_orders: Dict[str, str] = {}
    for fill in fills:
        trade_id = str(fill.get("id") or "")
        order_id = fill.get("order")
        if trade_id and order_id:
            trade_orders[trade_id] = str(order_id)

    raw_positions: list = []
    try:
        raw_positions = exchange.fetch_positions() or []
    except Exception as e:
        warnings.append(f"positions: {describe_exchange_error(e)}")

    bills: List[dict] = []
    if hasattr(exchange, "privateGetAccountBills"):
        try:
            bills = _fetch_bills(exchange)
        except Exception as e:
            warnings.append(f"bills: {describe_exchange_error(e)}")

    for bill in bills:
        bill_trade_id = str(bill.get("tradeId") or "")
        bill_order_id = bill.get("ordId")
        if bill_trade_id and bill_trade_id != "0" and bill_order_id:
            trade_orders.setdefault(bill_trade_id, str(bill_order_id))

    positions = _parse_positions(
        exchange, raw_positions, trade_orders, total_equity, backfill_orders,
    )
    unrealized_pnl = (
        sum(p["unrealized_pnl"] for p in positions)
        if positions else balance_unrealized
    )

    positions_history: list = []
    if is_derivative and hasattr(exchange, "privateGetAccountPositionsHistory"):
        try:
            inst_type = "SWAP" if market_type == MarketType.SWAP else "FUTURES"
            history_resp = exchange.privateGetAccountPositionsHistory({
                "instType": inst_type,
                "limit": str(_HISTORY_LIMIT),
            }) or {}
            positions_history = history_resp.get("data") or []
        except Exception as e:
            warnings.append(f"position_history: {describe_exchange_error(e)}")

    closed_trades, realized_pnl, winning_trades, losing_trades = _closed_trade_stats(
        bills, positions_history, is_derivative,
    )
    win_rate = (winning_trades / closed_trades * 100) if closed_trades > 0 else 0.0

    open_orders = 0
    try:
        open_orders = len(exchange.fetch_open_orders() or [])
    except Exception as e:
        warnings.append(f"open_orders: {describe_exchange_error(e)}")

    trades = _normalize_trades(exchange, fills, bills, cfg)

    # Account return is derived purely from exchange account figures:
    # initial equity = current equity - (realized + unrealized PnL).
    total_pnl = realized_pnl + unrealized_pnl
    initial_equity = total_equity - total_pnl
    if initial_equity <= 0:
        initial_equity = total_equity if total_equity > 0 else 0.0
    total_return_pct = (
        total_pnl / initial_equity * 100 if initial_equity > 0 else 0.0
    )
    today_pnl = _today_pnl(bills)
    today_base = total_equity - today_pnl
    today_return_pct = today_pnl / today_base * 100 if today_base > 0 else 0.0
    total_fees = sum(
        abs(float(trade.get("fee") or 0)) for trade in trades
    )

    snapshot = {
        "fetched_at": datetime.now().isoformat(),
        "exchange": cfg.get("exchange_id") or "okx",
        "config_id": cfg.get("id"),
        "feasible": True,
        "total_equity": total_equity,
        "available_balance": available_balance,
        "initial_equity": initial_equity,
        "total_pnl": total_pnl,
        "total_return_pct": total_return_pct,
        "unrealized_pnl": unrealized_pnl,
        "realized_pnl": realized_pnl,
        "fees": total_fees,
        "today_pnl": today_pnl,
        "today_return_pct": today_return_pct,
        "win_rate": win_rate,
        "closed_trades": closed_trades,
        "winning_trades": winning_trades,
        "losing_trades": losing_trades,
        "total_trades": len(trades),
        "open_orders": open_orders,
        "positions": positions,
        "trades": trades,
        "warnings": warnings,
    }

    with _CACHE_LOCK:
        _CACHE[key] = (now, copy.deepcopy(snapshot))
        _LAST_GOOD[key] = copy.deepcopy(snapshot)
    _write_disk_snapshot(key, snapshot)
    return snapshot


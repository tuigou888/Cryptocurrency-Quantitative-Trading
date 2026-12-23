"""Aggregated dashboard summary for the home page.

All account figures (equity, balances, positions, fills, realized and
unrealized PnL, win rate, fees) are read live from the configured exchange
account (OKX by default). Persisted equity snapshots are only used for the
historical curve and drawdown trend, and each live reading is appended to it.
"""

import math
from datetime import datetime
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify

from dashboard.auth import require_auth
from dashboard.trading_control import controller
from data.storage import DataStorage
from exchange.config_manager import get_exchange_config, list_exchange_configs
from portfolio import account_service
from utils.logger import logger

bp = Blueprint("dashboard", __name__)

MAX_RECENT_TRADES = 10
SNAPSHOT_MIN_INTERVAL_SECONDS = 60


def _round(value: Optional[float], digits: int = 2) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _build_equity_chart(
    snapshots: List[Dict[str, Any]],
    initial_equity: Optional[float],
) -> Optional[dict]:
    if not snapshots:
        return None
    timestamps = [s.get("timestamp") or "" for s in snapshots]
    equities = [_round(s.get("total_equity"), 4) or 0.0 for s in snapshots]
    annotations = []
    if initial_equity:
        annotations.append({
            "type": "initial_capital",
            "y": _round(initial_equity, 2),
            "text": f"初始权益 ${initial_equity:,.0f}",
        })
    return {
        "chart_type": "equity_curve",
        "title": "账户权益曲线",
        "subtitle": f"共 {len(snapshots)} 个实际账户快照",
        "x_axis": {"type": "datetime", "data": timestamps},
        "series": [{
            "name": "账户权益",
            "type": "line",
            "data": equities,
            "smooth": True,
            "symbol": "none",
            "lineStyle": {"color": "#00d4aa", "width": 2},
            "areaStyle": {"color": "rgba(0,212,170,0.08)"},
        }],
        "annotations": annotations,
    }


def _build_drawdown_chart(snapshots: List[Dict[str, Any]]) -> Optional[dict]:
    if len(snapshots) < 2:
        return None
    timestamps = [s.get("timestamp") or "" for s in snapshots]
    equities = [float(s.get("total_equity") or 0) for s in snapshots]
    peak = 0.0
    drawdowns = []
    for equity in equities:
        peak = max(peak, equity)
        drawdowns.append(round((equity - peak) / peak * 100, 2) if peak > 0 else 0.0)
    return {
        "chart_type": "drawdown",
        "title": "账户回撤曲线",
        "subtitle": f"最大回撤 {min(drawdowns):.2f}%" if drawdowns else "",
        "x_axis": {"type": "datetime", "data": timestamps},
        "series": [{
            "name": "回撤",
            "type": "line",
            "data": drawdowns,
            "symbol": "none",
            "lineStyle": {"color": "#ff4757", "width": 1.5},
            "areaStyle": {"color": "rgba(255,71,87,0.15)", "origin": "start"},
        }],
        "annotations": [],
    }


def _compute_drawdown_pct(equities: List[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for equity in equities:
        peak = max(peak, equity)
        if peak > 0:
            dd = (peak - equity) / peak * 100
            max_dd = max(max_dd, dd)
    return max_dd


def _compute_sharpe(snapshots: List[Dict[str, Any]]) -> Optional[float]:
    """Annualised Sharpe from daily closing equity snapshots."""
    daily: Dict[str, float] = {}
    for s in snapshots:
        ts = str(s.get("timestamp") or "")
        day = ts[:10]
        if not day:
            continue
        daily[day] = float(s.get("total_equity") or 0)
    days = sorted(daily)
    if len(days) < 3:
        return None
    returns = []
    for prev, cur in zip(days, days[1:]):
        if daily[prev] > 0:
            returns.append(daily[cur] / daily[prev] - 1)
    if len(returns) < 2:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    std = math.sqrt(variance)
    if std <= 0:
        return None
    return round(mean / std * math.sqrt(365), 2)


def _active_config_id(live_status: Dict[str, Any], storage: DataStorage) -> Optional[str]:
    if live_status.get("config_id"):
        return live_status["config_id"]
    latest = storage.get_latest_equity_config_id()
    configs = list_exchange_configs()
    if latest and any(c.get("id") == latest for c in configs):
        return latest
    for cfg in configs:
        if cfg.get("sandbox") is True and cfg.get("exchange_id") == "okx":
            return cfg.get("id")
    for cfg in configs:
        if cfg.get("sandbox") is True:
            return cfg.get("id")
    if configs:
        return configs[0].get("id")
    return None


def _infer_entry_trade(trades: List[Dict[str, Any]], symbol: str) -> Optional[dict]:
    """Return the trade that opened the current position cycle for ``symbol``."""
    symbol_trades = [t for t in trades if t.get("symbol") == symbol]
    chronological = list(reversed(symbol_trades))
    last_sell_index = -1
    for index, trade in enumerate(chronological):
        if str(trade.get("side") or "").lower() == "sell":
            last_sell_index = index
    for trade in chronological[last_sell_index + 1:]:
        if str(trade.get("side") or "").lower() == "buy":
            return trade
    return None


def _position_backfill(storage: DataStorage, config_id: Optional[str]) -> Dict[str, Dict[str, Any]]:
    try:
        history = storage.get_trade_history(limit=200, offset=0)
    except Exception:
        return {}
    trades = history.get("trades", [])
    if config_id:
        trades = [t for t in trades if t.get("config_id") in (None, "", config_id)]
    result: Dict[str, Dict[str, Any]] = {}
    symbols = {t.get("symbol") for t in trades if t.get("symbol")}
    for symbol in symbols:
        opening = _infer_entry_trade(trades, symbol)
        if opening:
            result[symbol] = {
                "order_id": opening.get("id"),
                "opened_at": opening.get("time"),
            }
    return result


def _record_snapshot(
    storage: DataStorage,
    config_id: Optional[str],
    snapshot: Dict[str, Any],
    total_equity: float,
    initial_equity: float,
    base_snapshots: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    existing = list(base_snapshots) if base_snapshots is not None else (
        storage.get_equity_snapshots(config_id=config_id, limit=2000) if config_id else []
    )
    should_save = not existing
    if existing and total_equity > 0:
        last = existing[-1]
        last_equity = float(last.get("total_equity") or 0)
        try:
            last_ts = datetime.fromisoformat(str(last.get("timestamp") or ""))
            elapsed = (datetime.now() - last_ts).total_seconds()
        except (TypeError, ValueError):
            elapsed = SNAPSHOT_MIN_INTERVAL_SECONDS + 1
        # Record at most once a minute, or earlier when equity moved > 0.1%.
        should_save = (
            elapsed >= SNAPSHOT_MIN_INTERVAL_SECONDS
            or abs(last_equity - total_equity) > max(0.01, abs(last_equity) * 0.001)
        )
    if total_equity > 0 and should_save:
        storage.save_equity_snapshot(
            config_id,
            total_equity=total_equity,
            available_balance=float(snapshot.get("available_balance") or 0),
            unrealized_pnl=float(snapshot.get("unrealized_pnl") or 0),
            position_value=sum(
                float(p.get("position_value") or 0)
                for p in snapshot.get("positions", [])
            ),
            initial_equity=initial_equity if initial_equity > 0 else None,
        )
        existing.append({
            "timestamp": datetime.now().isoformat(),
            "total_equity": total_equity,
            "initial_equity": initial_equity if initial_equity > 0 else None,
        })
    return existing


def _empty_summary(
    live_status: Dict[str, Any],
    config_id: Optional[str],
    config_name: Optional[str],
    cfg: Optional[dict],
    error: Optional[str],
) -> dict:
    return {
        "has_data": False,
        "running": bool(live_status.get("running")),
        "config_id": config_id,
        "config_name": config_name,
        "exchange": (cfg or {}).get("exchange_id"),
        "strategy_id": live_status.get("strategy_id"),
        "strategy": live_status.get("strategy"),
        "symbol": live_status.get("symbol"),
        "timeframe": live_status.get("timeframe"),
        "dry_run": live_status.get("dry_run"),
        "sandbox": (cfg or {}).get("sandbox"),
        "started_at": live_status.get("started_at"),
        "last_price": live_status.get("last_price"),
        "last_signal": live_status.get("last_signal"),
        "last_tick_at": live_status.get("last_tick_at"),
        "error": error or live_status.get("error"),
        "account": {
            "total_equity": 0.0,
            "available_balance": 0.0,
            "initial_equity": 0.0,
            "total_return_pct": 0.0,
            "today_pnl": 0.0,
            "today_return_pct": 0.0,
            "unrealized_pnl": 0.0,
            "position_value": 0.0,
            "position_ratio": 0.0,
            "open_orders": 0,
        },
        "metrics": {
            "win_rate": 0.0,
            "max_drawdown_pct": 0.0,
            "sharpe_ratio": None,
            "total_trades": 0,
            "closed_trades": 0,
            "realized_pnl": 0.0,
            "fees": 0.0,
        },
        "positions": [],
        "equity_curve": None,
        "drawdown": None,
        "trades": [],
        "updated_at": datetime.now().isoformat(),
    }


@bp.route("/api/dashboard/summary", methods=["GET"])
@require_auth
def api_dashboard_summary():
    storage = DataStorage()
    live_status = controller.status()

    config_id = _active_config_id(live_status, storage)
    cfg = get_exchange_config(config_id) if config_id else None
    config_name = live_status.get("config_name") or (cfg or {}).get("name") or config_id

    if cfg is None:
        return jsonify(_empty_summary(live_status, config_id, config_name, cfg, None))

    try:
        snapshot = account_service.fetch_account_snapshot(
            cfg, backfill_orders=_position_backfill(storage, config_id),
        )
    except account_service.AccountSnapshotError as e:
        logger.warning(f"Failed to read live account snapshot: {e}")
        return jsonify(_empty_summary(
            live_status, config_id, config_name, cfg, str(e),
        ))

    total_equity = float(snapshot.get("total_equity") or 0)
    available_balance = float(snapshot.get("available_balance") or 0)
    unrealized_pnl = float(snapshot.get("unrealized_pnl") or 0)
    realized_pnl = float(snapshot.get("realized_pnl") or 0)
    fees = float(snapshot.get("fees") or 0)
    today_pnl = float(snapshot.get("today_pnl") or 0)
    positions = snapshot.get("positions", [])
    trades = snapshot.get("trades", [])[:MAX_RECENT_TRADES]
    closed_trades = int(snapshot.get("closed_trades") or 0)
    win_rate = float(snapshot.get("win_rate") or 0)
    open_orders = int(snapshot.get("open_orders") or 0)

    initial_equity = float(snapshot.get("initial_equity") or 0)
    total_return_pct = float(snapshot.get("total_return_pct") or 0)
    today_return_pct = float(snapshot.get("today_return_pct") or 0)

    position_value = sum(float(p.get("position_value") or 0) for p in positions)
    for row in positions:
        row["allocation_pct"] = (
            float(row.get("position_value") or 0) / total_equity * 100
            if total_equity > 0 else 0.0
        )
    existing_snapshots = (
        storage.get_equity_snapshots(config_id=config_id, limit=2000)
        if config_id else []
    )
    # Keep only snapshots captured under the same account equity basis so
    # stale local-only snapshots cannot distort the live OKX curve.
    compatible = [
        s for s in existing_snapshots
        if s.get("initial_equity") is None
        or initial_equity <= 0
        or abs(float(s.get("initial_equity") or 0) - initial_equity)
        <= max(1.0, initial_equity * 0.01)
    ]
    snapshots = _record_snapshot(
        storage, config_id, snapshot, total_equity, initial_equity,
        base_snapshots=compatible,
    )
    equities = [float(s.get("total_equity") or 0) for s in snapshots]
    max_drawdown_pct = _compute_drawdown_pct(equities)
    sharpe_ratio = _compute_sharpe(snapshots)
    has_data = bool(total_equity > 0 or positions or trades or closed_trades)

    return jsonify({
        "has_data": has_data,
        "running": bool(live_status.get("running")),
        "config_id": config_id,
        "config_name": config_name,
        "exchange": snapshot.get("exchange") or (cfg or {}).get("exchange_id"),
        "strategy_id": live_status.get("strategy_id"),
        "strategy": live_status.get("strategy"),
        "symbol": live_status.get("symbol") or (
            positions[0].get("symbol") if positions else None
        ),
        "timeframe": live_status.get("timeframe"),
        "dry_run": live_status.get("dry_run"),
        "sandbox": cfg.get("sandbox"),
        "started_at": live_status.get("started_at"),
        "last_price": live_status.get("last_price"),
        "last_signal": live_status.get("last_signal"),
        "last_tick_at": live_status.get("last_tick_at"),
        "error": "; ".join(snapshot.get("warnings") or []) or None,
        "account": {
            "total_equity": _round(total_equity, 2),
            "available_balance": _round(available_balance, 2),
            "initial_equity": _round(initial_equity, 2),
            "total_return_pct": _round(total_return_pct, 2),
            "today_pnl": _round(today_pnl, 2),
            "today_return_pct": _round(today_return_pct, 2),
            "unrealized_pnl": _round(unrealized_pnl, 2),
            "position_value": _round(position_value, 2),
            "position_ratio": _round(
                position_value / total_equity * 100 if total_equity > 0 else 0.0,
                2,
            ),
            "open_orders": open_orders,
        },
        "metrics": {
            "win_rate": _round(win_rate, 1) or 0.0,
            "max_drawdown_pct": _round(max_drawdown_pct, 2) or 0.0,
            "sharpe_ratio": sharpe_ratio,
            "total_trades": int(snapshot.get("total_trades") or 0),
            "closed_trades": closed_trades,
            "realized_pnl": _round(realized_pnl, 2) or 0.0,
            "fees": _round(fees, 4) or 0.0,
        },
        "positions": positions,
        "equity_curve": _build_equity_chart(snapshots, initial_equity),
        "drawdown": _build_drawdown_chart(snapshots),
        "trades": trades,
        "updated_at": datetime.now().isoformat(),
    })

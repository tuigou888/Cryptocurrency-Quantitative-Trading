"""Aggregated dashboard summary for the home page.

Merges the live trading engine state (when running) with persisted equity,
position and trade snapshots so the home page can display realized returns,
account allocation and current positions even after the engine is stopped.
"""

import math
from datetime import datetime
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify

from dashboard.auth import require_auth
from dashboard.trading_control import controller
from data.storage import DataStorage
from exchange.config_manager import get_exchange_config, list_exchange_configs
from utils.logger import logger

bp = Blueprint("dashboard", __name__)

MAX_RECENT_TRADES = 10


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


def _build_equity_chart(snapshots: List[Dict[str, Any]], initial_equity: Optional[float]) -> Optional[dict]:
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
        "subtitle": f"共 {len(snapshots)} 个快照",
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


def _compute_today_pnl(snapshots: List[Dict[str, Any]]) -> tuple[float, float]:
    if not snapshots:
        return 0.0, 0.0
    today = datetime.now().date().isoformat()
    last = snapshots[-1]
    if str(last.get("timestamp") or "")[:10] != today:
        return 0.0, 0.0
    base = None
    for s in reversed(snapshots[:-1]):
        if str(s.get("timestamp") or "")[:10] != today:
            base = float(s.get("total_equity") or 0)
            break
    if base is None:
        base = float(last.get("initial_equity") or 0) or float(snapshots[0].get("total_equity") or 0)
    current = float(last.get("total_equity") or 0)
    pnl = current - base
    pct = (pnl / base * 100) if base > 0 else 0.0
    return pnl, pct


def _active_config_id(live_status: Dict[str, Any], storage: DataStorage) -> Optional[str]:
    if live_status.get("config_id"):
        return live_status["config_id"]
    latest = storage.get_latest_equity_config_id()
    if latest:
        return latest
    for cfg in list_exchange_configs():
        if cfg.get("sandbox") is True:
            return cfg.get("id")
    return None


def _position_rows(
    live_status: Dict[str, Any],
    snapshots: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    live_position = live_status.get("position") or {}
    if live_status.get("running") and live_position.get("side") and float(live_position.get("size") or 0) > 0:
        rows = [{
            "symbol": live_status.get("symbol") or "",
            "side": live_position.get("side"),
            "size": float(live_position.get("size") or 0),
            "entry_price": float(live_position.get("entry_price") or 0),
            "mark_price": float(live_position.get("mark_price") or live_position.get("entry_price") or 0),
            "unrealized_pnl": float(live_position.get("unrealized_pnl") or 0),
            "leverage": int(live_position.get("leverage") or 1),
        }]
    elif snapshots:
        rows = [{
            "symbol": p.get("symbol") or "",
            "side": p.get("side"),
            "size": float(p.get("size") or 0),
            "entry_price": float(p.get("entry_price") or 0),
            "mark_price": float(p.get("mark_price") or p.get("entry_price") or 0),
            "unrealized_pnl": float(p.get("unrealized_pnl") or 0),
            "leverage": int(p.get("leverage") or 1),
        } for p in snapshots]
    else:
        rows = []

    live_account = live_status.get("account") or {}
    total_equity = float(live_account.get("total_equity") or 0)
    if total_equity <= 0 and snapshots:
        total_equity = float(snapshots[-1].get("total_equity") or 0)

    for row in rows:
        row["position_value"] = row["mark_price"] * row["size"]
        row["allocation_pct"] = (
            row["position_value"] / total_equity * 100 if total_equity > 0 else 0.0
        )
        entry_value = row["entry_price"] * row["size"]
        row["unrealized_pnl_pct"] = (
            row["unrealized_pnl"] / entry_value * 100 if entry_value > 0 else 0.0
        )
    return rows


@bp.route("/api/dashboard/summary", methods=["GET"])
@require_auth
def api_dashboard_summary():
    storage = DataStorage()
    live_status = controller.status()

    config_id = _active_config_id(live_status, storage)
    snapshots = storage.get_equity_snapshots(config_id=config_id, limit=2000) if config_id else []
    positions_snapshot = storage.get_position_snapshots(config_id=config_id) if config_id else []
    stats = storage.get_trade_statistics(config_id=config_id) if config_id else {
        "total_trades": 0, "closed_trades": 0, "wins": 0,
        "losses": 0, "realized_pnl": 0.0, "win_rate": 0.0,
    }
    history = storage.get_trade_history(limit=max(MAX_RECENT_TRADES * 5, MAX_RECENT_TRADES), offset=0)
    recent_trades = history.get("trades", [])
    if config_id:
        recent_trades = [
            t for t in recent_trades
            if t.get("config_id") in (None, "", config_id)
        ]
    recent_trades = recent_trades[:MAX_RECENT_TRADES]

    cfg = get_exchange_config(config_id) if config_id else None
    config_name = live_status.get("config_name") or (cfg or {}).get("name") or config_id

    live_account = live_status.get("account") or {}
    latest_snapshot = snapshots[-1] if snapshots else None
    initial_equity = (
        live_account.get("initial_equity")
        or (latest_snapshot or {}).get("initial_equity")
        or (snapshots[0].get("initial_equity") if snapshots else None)
        or 0.0
    )
    total_equity = float(
        live_account.get("total_equity")
        or (latest_snapshot or {}).get("total_equity")
        or 0.0
    )
    available_balance = float(
        live_account.get("available_balance")
        if live_account.get("available_balance") is not None
        else (latest_snapshot or {}).get("available_balance") or 0.0
    )

    positions = _position_rows(live_status, positions_snapshot)
    position_value = sum(p["position_value"] for p in positions)
    if position_value <= 0 and live_account.get("position_value"):
        position_value = float(live_account["position_value"])
    unrealized_pnl = sum(p["unrealized_pnl"] for p in positions)
    if not positions and live_account.get("unrealized_pnl") is not None:
        unrealized_pnl = float(live_account["unrealized_pnl"])

    total_return_pct = (
        (total_equity - initial_equity) / initial_equity * 100
        if initial_equity and initial_equity > 0
        else 0.0
    )
    today_pnl, today_return_pct = _compute_today_pnl(snapshots)
    equities = [float(s.get("total_equity") or 0) for s in snapshots]
    max_drawdown_pct = _compute_drawdown_pct(equities)
    sharpe_ratio = _compute_sharpe(snapshots)

    has_data = bool(
        live_status.get("running")
        or snapshots
        or positions
        or stats.get("total_trades")
    )

    return jsonify({
        "has_data": has_data,
        "running": bool(live_status.get("running")),
        "config_id": config_id,
        "config_name": config_name,
        "exchange": live_status.get("exchange") or (cfg or {}).get("exchange_id"),
        "strategy_id": live_status.get("strategy_id"),
        "strategy": live_status.get("strategy"),
        "symbol": live_status.get("symbol") or (cfg and (cfg.get("symbol") or "")),
        "timeframe": live_status.get("timeframe"),
        "dry_run": live_status.get("dry_run"),
        "sandbox": live_status.get("sandbox"),
        "started_at": live_status.get("started_at"),
        "last_price": live_status.get("last_price"),
        "last_signal": live_status.get("last_signal"),
        "last_tick_at": live_status.get("last_tick_at"),
        "error": live_status.get("error"),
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
                position_value / total_equity * 100 if total_equity > 0 else 0.0, 2
            ),
            "open_orders": live_status.get("open_orders") or 0,
        },
        "metrics": {
            "win_rate": _round(stats.get("win_rate"), 1) or 0.0,
            "max_drawdown_pct": _round(max_drawdown_pct, 2) or 0.0,
            "sharpe_ratio": sharpe_ratio,
            "total_trades": int(stats.get("total_trades") or 0),
            "closed_trades": int(stats.get("closed_trades") or 0),
            "realized_pnl": _round(stats.get("realized_pnl"), 2) or 0.0,
        },
        "positions": positions,
        "equity_curve": _build_equity_chart(snapshots, initial_equity),
        "drawdown": _build_drawdown_chart(snapshots),
        "trades": recent_trades,
        "updated_at": datetime.now().isoformat(),
    })

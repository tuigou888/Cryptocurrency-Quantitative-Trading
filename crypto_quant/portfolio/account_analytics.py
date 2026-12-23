"""Risk and return analytics derived from the real exchange account.

Equity snapshots are persisted whenever the dashboard reads the live account
balance. These helpers combine that history with the current OKX account
snapshot to produce risk / monthly-return views without falling back to
simulated data.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from data.storage import DataStorage
from exchange.config_manager import get_exchange_config, list_exchange_configs
from portfolio import account_service


def resolve_account_config(config_id: Optional[str] = None) -> Optional[dict]:
    """Return the requested config, or the active/primary exchange config."""
    if config_id:
        return get_exchange_config(config_id)
    configs = list_exchange_configs()
    if not configs:
        return None
    try:
        latest = DataStorage().get_latest_equity_config_id()
    except Exception:
        latest = None
    if latest and any(c.get("id") == latest for c in configs):
        return get_exchange_config(latest)
    for cfg in configs:
        if cfg.get("sandbox") is True and cfg.get("exchange_id") == "okx":
            return get_exchange_config(cfg.get("id"))
    for cfg in configs:
        if cfg.get("sandbox") is True:
            return get_exchange_config(cfg.get("id"))
    for cfg in configs:
        if cfg.get("exchange_id") == "okx":
            return get_exchange_config(cfg.get("id"))
    return get_exchange_config(configs[0].get("id"))


def _parse_ts(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if value in (None, ""):
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1]
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.replace(tzinfo=None)
    except ValueError:
        return None


def _build_equity_series(
    cfg: dict,
    snapshot: Dict[str, Any],
    days: int,
) -> List[Tuple[datetime, float]]:
    config_id = cfg.get("id") or cfg.get("exchange_id")
    snapshots: List[Dict[str, Any]] = []
    try:
        snapshots = DataStorage().get_equity_snapshots(
            config_id=config_id, limit=5000,
        )
    except Exception:
        snapshots = []

    current_init = float(snapshot.get("initial_equity") or 0)
    allowed_drift = max(1.0, current_init * 0.05) if current_init > 0 else 0.0

    # Keep the latest contiguous run whose initial-equity baseline matches the
    # live snapshot. Older snapshots recorded under a different baseline are
    # excluded so the curve never mixes incompatible account readings.
    stable_reversed: List[Dict[str, Any]] = []
    for item in reversed(snapshots):
        initial = float(item.get("initial_equity") or 0)
        if (
            allowed_drift
            and initial > 0
            and abs(initial - current_init) > allowed_drift
        ):
            break
        stable_reversed.append(item)
    stable = list(reversed(stable_reversed))

    now = datetime.now()
    cutoff = now - timedelta(days=max(1, int(days)))
    series: List[Tuple[datetime, float]] = []
    for item in stable:
        timestamp = _parse_ts(item.get("timestamp"))
        equity = float(item.get("total_equity") or 0)
        if timestamp is None or equity <= 0 or timestamp < cutoff:
            continue
        series.append((timestamp, equity))

    current_equity = float(snapshot.get("total_equity") or 0)
    if current_equity > 0:
        live_ts = _parse_ts(snapshot.get("fetched_at")) or now
        if series and abs((live_ts - series[-1][0]).total_seconds()) < 1:
            series[-1] = (live_ts, current_equity)
        elif not series or live_ts >= series[-1][0]:
            series.append((live_ts, current_equity))
        elif series:
            series[-1] = (series[-1][0], current_equity)
    return series


def _iso(timestamp: datetime) -> str:
    return timestamp.isoformat()


def _period_label(median_seconds: float, same_day: bool) -> str:
    if same_day:
        if median_seconds >= 3600:
            return f"约 {median_seconds / 3600:.1f} 小时"
        if median_seconds >= 60:
            return f"约 {median_seconds / 60:.0f} 分钟"
        return f"约 {max(1, int(median_seconds))} 秒"
    if median_seconds >= 86400:
        return f"约 {median_seconds / 86400:.1f} 天"
    return f"约 {max(1, int(median_seconds / 3600))} 小时"


def _account_source(cfg: dict, snapshot: Dict[str, Any], **extra) -> dict:
    source = {
        "type": "account",
        "exchange": snapshot.get("exchange") or cfg.get("exchange_id") or "okx",
        "exchange_name": str(
            snapshot.get("exchange") or cfg.get("exchange_id") or "okx"
        ).upper(),
        "config_id": cfg.get("id"),
        "config_name": cfg.get("name") or cfg.get("id"),
        "fetched_at": snapshot.get("fetched_at") or datetime.now().isoformat(),
        "note": "数据直接读取自 OKX 账户余额、成交与权益快照",
    }
    source.update(extra)
    return source


def _chart_response(chart_type: str, title: str, x_axis: dict, series: list,
                    subtitle: str = "", annotations: Optional[list] = None) -> dict:
    return {
        "chart_type": chart_type,
        "title": title,
        "subtitle": subtitle,
        "x_axis": x_axis,
        "series": series,
        "annotations": annotations or [],
    }


def build_account_risk(
    config_id: Optional[str] = None,
    days: int = 180,
    snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = resolve_account_config(config_id)
    if cfg is None:
        raise account_service.AccountSnapshotError("未找到可用的交易所配置")
    if snapshot is None:
        snapshot = account_service.fetch_account_snapshot(cfg, max_cache_age=120)

    series = _build_equity_series(cfg, snapshot, days)
    source = _account_source(cfg, snapshot, snapshots=len(series))

    returns: List[float] = []
    durations: List[float] = []
    for (prev_ts, prev_eq), (cur_ts, cur_eq) in zip(series, series[1:]):
        if prev_eq > 0 and cur_ts > prev_ts:
            returns.append(cur_eq / prev_eq - 1)
            durations.append((cur_ts - prev_ts).total_seconds())

    if not returns:
        empty = _chart_response(
            "drawdown", "账户回撤曲线", {"type": "datetime", "data": []}, [],
            subtitle="账户权益快照不足",
        )
        return {
            "summary": {
                "var_95": 0.0,
                "cvar_95": 0.0,
                "volatility": 0.0,
                "max_drawdown_pct": 0.0,
                "period_label": "",
            },
            "risk_metrics": [],
            "equity_chart": empty,
            "drawdown_chart": empty,
            "dd_dist_chart": empty,
            "return_dist_chart": empty,
            "rolling_sharpe_chart": {},
            "source": source,
            "insufficient_data": True,
            "snapshot": _snapshot_summary(snapshot),
        }

    timestamps = [_iso(ts) for ts, _ in series]
    equities = [float(eq) for _, eq in series]
    peak = 0.0
    drawdowns: List[float] = []
    for equity in equities:
        peak = max(peak, equity)
        drawdowns.append(round((equity - peak) / peak * 100, 4) if peak > 0 else 0.0)
    max_drawdown = abs(min(drawdowns)) if drawdowns else 0.0

    median_seconds = float(np.median(durations))
    same_day = series[0][0].date() == series[-1][0].date()
    if median_seconds <= 0:
        median_seconds = 60.0
    periods_per_year = 365.0 * 86400.0 / median_seconds
    scale = float(np.sqrt(periods_per_year))

    ret_arr = np.array(returns, dtype=float)
    mean_return = float(np.mean(ret_arr))
    std_return = float(np.std(ret_arr, ddof=1)) if len(ret_arr) > 1 else 0.0
    var_95 = float(np.percentile(ret_arr, 5)) if len(ret_arr) > 0 else 0.0
    tail = ret_arr[ret_arr <= var_95]
    cvar_95 = float(np.mean(tail)) if len(tail) > 0 else 0.0
    downside = ret_arr[ret_arr < 0]
    downside_std = float(np.std(downside, ddof=1)) if len(downside) > 1 else 0.0
    volatility = std_return * scale * 100.0
    sharpe = (mean_return / std_return * scale) if std_return > 0 else 0.0
    sortino = (mean_return / downside_std * scale) if downside_std > 0 else 0.0
    calmar = (
        (float(snapshot.get("total_return_pct") or 0) / max_drawdown)
        if max_drawdown > 0 else 0.0
    )
    period_label = _period_label(median_seconds, same_day)
    initial_equity = float(snapshot.get("initial_equity") or 0)

    fig_eq = _chart_response(
        "equity_curve", "账户权益曲线",
        {"type": "datetime", "data": timestamps},
        [{
            "name": "账户权益",
            "type": "line",
            "data": [round(eq, 4) for eq in equities],
            "smooth": True,
            "symbol": "none",
            "lineStyle": {"color": "#00d4aa", "width": 2},
            "areaStyle": {"color": "rgba(0,212,170,0.08)"},
        }],
        subtitle=f"共 {len(series)} 个实际账户快照",
        annotations=([{
            "type": "initial_capital",
            "y": round(initial_equity, 2),
            "text": f"初始权益 ${initial_equity:,.0f}",
        }] if initial_equity else []),
    )

    fig_dd = _chart_response(
        "drawdown", "账户回撤曲线",
        {"type": "datetime", "data": timestamps},
        [{
            "name": "账户回撤",
            "type": "line",
            "data": drawdowns,
            "symbol": "none",
            "lineStyle": {"color": "#ff4757", "width": 1.5},
            "areaStyle": {"color": "rgba(255,71,87,0.15)", "origin": "start"},
        }],
        subtitle=f"最大回撤: -{max_drawdown:.2f}%",
        annotations=[{
            "type": "max_drawdown_point",
            "x": timestamps[int(np.argmin(drawdowns))],
            "y": drawdowns[int(np.argmin(drawdowns))],
            "text": f"最大回撤 -{max_drawdown:.2f}%",
        }],
    )

    hist, bin_edges = np.histogram(ret_arr * 100, bins=min(30, max(5, len(ret_arr) // 2)))
    bin_centers = [
        round(float((bin_edges[i] + bin_edges[i + 1]) / 2), 4)
        for i in range(len(hist))
    ]
    fig_ret = _chart_response(
        "return_distribution", "账户收益分布",
        {"type": "value", "data": [str(c) for c in bin_centers]},
        [{
            "name": "频次",
            "type": "bar",
            "data": [int(h) for h in hist],
            "itemStyle": {
                "color": "rgba(74,144,217,0.7)",
                "borderColor": "#6ab0ff",
                "borderWidth": 1,
            },
        }],
        subtitle=f"每 {period_label} 收益率均值: {mean_return * 100:.4f}%",
        annotations=[{
            "type": "mean_line",
            "x": str(round(mean_return * 100, 4)),
            "text": f"均值: {mean_return * 100:.4f}%",
        }],
    )

    window = min(30, len(returns) // 2)
    rolling_chart: dict = {}
    if window >= 5:
        rolling_values: List[Optional[float]] = []
        for index in range(len(returns)):
            if index + 1 < window:
                rolling_values.append(None)
                continue
            chunk = ret_arr[index + 1 - window:index + 1]
            chunk_std = float(np.std(chunk, ddof=1)) if len(chunk) > 1 else 0.0
            if chunk_std > 0:
                value = float(np.mean(chunk)) / chunk_std * scale
                rolling_values.append(round(value, 4))
            else:
                rolling_values.append(None)
        tick_window = window * median_seconds / (86400.0 if not same_day else 3600.0)
        unit = "天" if not same_day else "小时"
        rolling_chart = _chart_response(
            "rolling_sharpe", "账户滚动夏普",
            {"type": "datetime", "data": timestamps[1:]},
            [{
                "name": "滚动夏普",
                "type": "line",
                "data": rolling_values,
                "symbol": "none",
                "lineStyle": {"color": "#ffa502", "width": 1.5},
                "markLine": {"data": [
                    {"yAxis": 1, "label": {"formatter": "夏普=1"},
                     "lineStyle": {"color": "#00d4aa"}},
                    {"yAxis": 0, "label": {"formatter": "夏普=0"},
                     "lineStyle": {"color": "#888"}},
                ]},
            }],
            subtitle=f"窗口: {window} 期 (约 {tick_window:.1f} {unit}) | 账户权益快照",
        )

    account = _snapshot_summary(snapshot)
    risk_metrics = [
        {"metric": "账户权益 (USDT)", "value": f"${account['total_equity']:,.2f}"},
        {"metric": "账户总收益率", "value": f"{account['total_return_pct']:.2f}%"},
        {"metric": "已实现盈亏 (扣费)", "value": f"${account['realized_pnl']:.2f}"},
        {"metric": "未实现盈亏", "value": f"${account['unrealized_pnl']:.2f}"},
        {"metric": "累计手续费", "value": f"${account.get('fees', 0.0):.2f}"},
        {"metric": "最大回撤", "value": f"-{max_drawdown:.2f}%"},
        {"metric": "VaR (95%)", "value": f"{var_95 * 100:.2f}%"},
        {"metric": "CVaR / 期望损失 (95%)", "value": f"{cvar_95 * 100:.2f}%"},
        {"metric": "年化波动率", "value": f"{volatility:.2f}%"},
        {"metric": "夏普比率", "value": f"{sharpe:.2f}"},
        {"metric": "Sortino比率", "value": f"{sortino:.2f}"},
        {"metric": "Calmar比率", "value": f"{calmar:.2f}"},
        {"metric": f"平均每期收益率 ({period_label})", "value": f"{mean_return * 100:.4f}%"},
        {"metric": f"每期波动率 ({period_label})", "value": f"{std_return * 100:.4f}%"},
        {"metric": "最大单期亏损", "value": f"{float(np.min(ret_arr)) * 100:.2f}%"},
        {"metric": "最大单期盈利", "value": f"{float(np.max(ret_arr)) * 100:.2f}%"},
        {"metric": "正收益期占比", "value": f"{float(np.mean(ret_arr > 0)) * 100:.1f}%"},
        {"metric": "平仓交易数", "value": str(account["closed_trades"])},
        {"metric": "胜率", "value": f"{account['win_rate']:.1f}%"},
    ]

    return {
        "summary": {
            "var_95": round(var_95 * 100, 2),
            "cvar_95": round(cvar_95 * 100, 2),
            "volatility": round(volatility, 2),
            "max_drawdown_pct": round(max_drawdown, 2),
            "period_label": period_label,
        },
        "risk_metrics": risk_metrics,
        "equity_chart": fig_eq,
        "drawdown_chart": fig_dd,
        "dd_dist_chart": fig_dd,
        "return_dist_chart": fig_ret,
        "rolling_sharpe_chart": rolling_chart,
        "source": source,
        "insufficient_data": False,
        "snapshot": account,
    }


def _snapshot_summary(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "total_equity": float(snapshot.get("total_equity") or 0),
        "available_balance": float(snapshot.get("available_balance") or 0),
        "initial_equity": float(snapshot.get("initial_equity") or 0),
        "total_pnl": float(snapshot.get("total_pnl") or 0),
        "total_return_pct": float(snapshot.get("total_return_pct") or 0),
        "unrealized_pnl": float(snapshot.get("unrealized_pnl") or 0),
        "realized_pnl": float(snapshot.get("realized_pnl") or 0),
        "fees": float(snapshot.get("fees") or 0),
        "today_pnl": float(snapshot.get("today_pnl") or 0),
        "win_rate": float(snapshot.get("win_rate") or 0),
        "closed_trades": int(snapshot.get("closed_trades") or 0),
        "total_trades": int(snapshot.get("total_trades") or 0),
    }


def build_account_monthly_returns(
    config_id: Optional[str] = None,
    days: int = 365,
    snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    cfg = resolve_account_config(config_id)
    if cfg is None:
        raise account_service.AccountSnapshotError("未找到可用的交易所配置")
    if snapshot is None:
        snapshot = account_service.fetch_account_snapshot(cfg, max_cache_age=120)

    series = _build_equity_series(cfg, snapshot, days)
    source = _account_source(
        cfg, snapshot, snapshots=len(series),
        note="月度收益按 OKX 实际账户权益快照首尾计算",
    )
    x_axis_data = [str(m) for m in range(1, 13)]

    monthly: Dict[str, List[Tuple[datetime, float]]] = {}
    for ts, equity in series:
        key = ts.strftime("%Y-%m")
        monthly.setdefault(key, []).append((ts, equity))

    points = []
    years = set()
    for key in sorted(monthly):
        values = monthly[key]
        if len(values) < 2:
            continue
        start_eq = values[0][1]
        end_eq = values[-1][1]
        if start_eq <= 0:
            continue
        pct = round((end_eq - start_eq) / start_eq * 100, 2)
        year, month = key.split("-")
        years.add(int(year))
        points.append({"x": str(int(month)), "y": year, "value": pct})

    if not points:
        return {
            "chart_type": "monthly_heatmap",
            "title": "账户月度收益热力图",
            "subtitle": "OKX 账户权益快照不足，至少需要同一月份内 2 个账户快照",
            "x_axis": {"type": "category", "data": x_axis_data},
            "series": [],
            "annotations": [],
            "source": source,
            "insufficient_data": True,
            "snapshot": _snapshot_summary(snapshot),
        }

    max_abs = max(abs(p["value"]) for p in points)
    min_pct = min(p["value"] for p in points)
    max_pct = max(p["value"] for p in points)
    return {
        "chart_type": "monthly_heatmap",
        "title": "账户月度收益热力图",
        "subtitle": f"收益范围: {min_pct:.2f}% ~ {max_pct:.2f}% (基于 OKX 实际账户权益快照)",
        "x_axis": {"type": "category", "data": x_axis_data},
        "series": [{
            "name": "账户月度收益率",
            "type": "heatmap",
            "data": points,
            "yAxisData": [str(y) for y in sorted(years)],
            "label": {"show": True, "formatter": "{c}%"},
            "emphasis": {
                "itemStyle": {"shadowBlur": 10, "shadowColor": "rgba(0,0,0,0.5)"},
            },
        }],
        "annotations": [{
            "type": "visualMap",
            "min": round(-max_abs, 2),
            "max": round(max_abs, 2),
            "inRange": {"color": ["#ff4757", "#2a2a4a", "#00d4aa"]},
        }],
        "source": source,
        "insufficient_data": False,
        "snapshot": _snapshot_summary(snapshot),
    }

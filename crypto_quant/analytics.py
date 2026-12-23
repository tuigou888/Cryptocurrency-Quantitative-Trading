"""Shared analytics calculations used across dashboard and portfolio modules."""

from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd

SNAPSHOT_BASELINE_TOLERANCE_PCT = 0.01


def build_chart_payload(
    chart_type: str,
    title: str,
    x_axis: dict,
    series: list,
    subtitle: str = "",
    annotations: Optional[list] = None,
) -> Dict[str, Any]:
    """Build the shared ECharts-ready chart payload shape."""
    return {
        "chart_type": chart_type,
        "title": title,
        "subtitle": subtitle,
        "x_axis": x_axis,
        "series": series,
        "annotations": annotations or [],
    }


def compute_drawdown_series(equities: Sequence[float]) -> List[float]:
    """Return percentage drawdown from the rolling peak for each equity point."""
    peak = 0.0
    drawdowns: List[float] = []
    for equity in equities:
        value = float(equity)
        peak = max(peak, value)
        drawdowns.append((value - peak) / peak * 100 if peak > 0 else 0.0)
    return drawdowns


def compute_max_drawdown(equities: Sequence[float]) -> tuple[float, float]:
    """Return (max drawdown amount, max drawdown percentage) from an equity path."""
    peak = 0.0
    max_amount = 0.0
    max_pct = 0.0
    for equity in equities:
        value = float(equity)
        peak = max(peak, value)
        if peak <= 0:
            continue
        amount = peak - value
        pct = amount / peak * 100
        if amount > max_amount:
            max_amount = amount
        if pct > max_pct:
            max_pct = pct
    return max_amount, max_pct


def compute_max_drawdown_pct(equities: Sequence[float]) -> float:
    return compute_max_drawdown(equities)[1]


def annualized_sharpe(
    returns: Sequence[float],
    periods_per_year: float,
) -> Optional[float]:
    """Return sample-std annualized Sharpe, or None when undefined."""
    values = [float(r) for r in returns]
    if len(values) < 2:
        return None
    mean = sum(values) / len(values)
    variance = sum((r - mean) ** 2 for r in values) / (len(values) - 1)
    std = variance ** 0.5
    if std <= 0:
        return None
    return mean / std * (periods_per_year ** 0.5)


def snapshot_baseline_matches(
    snapshot_initial: Any,
    current_initial: float,
    tolerance_pct: float = SNAPSHOT_BASELINE_TOLERANCE_PCT,
) -> bool:
    """Return whether a snapshot belongs to the same initial-equity basis."""
    if current_initial <= 0 or snapshot_initial is None:
        return True
    try:
        snapshot_value = float(snapshot_initial)
    except (TypeError, ValueError):
        return False
    if snapshot_value <= 0:
        return True
    allowed_drift = max(1.0, float(current_initial) * tolerance_pct)
    return abs(snapshot_value - float(current_initial)) <= allowed_drift


def filter_compatible_snapshots(
    snapshots: Iterable[Dict[str, Any]],
    current_initial: float,
    tolerance_pct: float = SNAPSHOT_BASELINE_TOLERANCE_PCT,
    contiguous: bool = False,
) -> List[Dict[str, Any]]:
    """Keep snapshots recorded under the same account equity baseline."""
    items = list(snapshots)
    if contiguous:
        compatible_reversed = []
        for item in reversed(items):
            if not snapshot_baseline_matches(
                item.get("initial_equity"), current_initial, tolerance_pct,
            ):
                break
            compatible_reversed.append(item)
        return list(reversed(compatible_reversed))
    return [
        item for item in items
        if snapshot_baseline_matches(
            item.get("initial_equity"), current_initial, tolerance_pct,
        )
    ]


def compute_monthly_period_returns(equity_curve: Sequence[dict]) -> pd.DataFrame:
    """Aggregate an equity curve into first/last monthly equity and percentage return."""
    eq_df = pd.DataFrame(equity_curve)
    if eq_df.empty or "equity" not in eq_df or "timestamp" not in eq_df:
        return pd.DataFrame(columns=["month", "start", "end", "pct"])
    eq_df["timestamp"] = pd.to_datetime(eq_df["timestamp"])
    eq_df["month"] = eq_df["timestamp"].dt.to_period("M")
    monthly = eq_df.groupby("month").agg(
        start=("equity", "first"), end=("equity", "last"),
    )
    monthly["pct"] = (monthly["end"] - monthly["start"]) / monthly["start"] * 100
    return monthly.reset_index()


def compute_backtest_risk(result: Any) -> Optional[Dict[str, Any]]:
    """Compute backtest risk metrics shared by legacy Plotly and v1 ECharts routes."""
    eq_df = pd.DataFrame(result.equity_curve)
    if eq_df.empty:
        return None

    eq_df["timestamp"] = pd.to_datetime(eq_df["timestamp"])
    eq_df.set_index("timestamp", inplace=True)
    eq_df["returns"] = eq_df["equity"].pct_change()
    eq_df["drawdown_pct"] = compute_drawdown_series(eq_df["equity"])
    eq_df["drawdown"] = eq_df["drawdown_pct"]

    returns = eq_df["returns"].dropna()
    daily_returns = returns.resample("D").sum()
    var_95 = daily_returns.quantile(0.05) if len(daily_returns) > 0 else 0
    cvar_95 = (
        daily_returns[daily_returns <= var_95].mean()
        if len(daily_returns) > 0 and var_95 < 0
        else 0
    )
    volatility = (
        daily_returns.std() * np.sqrt(365) * 100 if len(daily_returns) > 1 else 0
    )
    downside = daily_returns[daily_returns < 0]
    sortino = (
        daily_returns.mean() / downside.std() * np.sqrt(365)
        if len(downside) > 1
        else 0
    )
    calmar = (
        result.total_return_pct / result.max_drawdown_pct
        if result.max_drawdown_pct > 0
        else 0
    )

    rolling_sharpe = (
        returns.rolling(30).mean() / returns.rolling(30).std() * np.sqrt(365 * 24)
    )
    rolling_valid = rolling_sharpe.iloc[30:] if len(returns) > 30 else rolling_sharpe.iloc[0:0]

    risk_metrics = [
        {"metric": "最大回撤", "value": f"-{result.max_drawdown_pct:.2f}%"},
        {"metric": "VaR (95%)", "value": f"{var_95 * 100:.2f}%"},
        {"metric": "CVaR / 期望损失 (95%)", "value": f"{cvar_95 * 100:.2f}%"},
        {"metric": "年化波动率", "value": f"{volatility:.2f}%"},
        {"metric": "夏普比率", "value": f"{result.sharpe_ratio:.2f}"},
        {"metric": "Sortino比率", "value": f"{sortino:.2f}"},
        {"metric": "Calmar比率", "value": f"{calmar:.2f}"},
        {"metric": "日均收益率", "value": f"{daily_returns.mean() * 100:.4f}%"},
        {"metric": "日均波动率", "value": f"{daily_returns.std() * 100:.4f}%"},
        {"metric": "最大单日亏损", "value": f"{daily_returns.min() * 100:.2f}%"},
        {"metric": "最大单日盈利", "value": f"{daily_returns.max() * 100:.2f}%"},
        {"metric": "正收益天数占比", "value": f"{(daily_returns > 0).mean() * 100:.1f}%"},
    ]

    return {
        "eq_df": eq_df,
        "returns": returns,
        "daily_returns": daily_returns,
        "var_95": var_95,
        "cvar_95": cvar_95,
        "volatility": volatility,
        "sortino": sortino,
        "calmar": calmar,
        "rolling_valid": rolling_valid,
        "risk_metrics": risk_metrics,
        "summary": {
            "max_drawdown_pct": round(result.max_drawdown_pct, 2),
            "var_95": round(var_95 * 100, 2),
            "cvar_95": round(cvar_95 * 100, 2),
            "volatility": round(volatility, 2),
        },
    }

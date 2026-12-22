import numpy as np
import pandas as pd
import plotly.graph_objects as go
from flask import Blueprint, jsonify, request

from dashboard.common import run_backtest
from dashboard.constants import DARK_LAYOUT, DARK_MARGIN, fig_to_json
from dashboard.validators import validate_float_param, validate_int_param

bp = Blueprint("risk", __name__)


def build_risk_data(days=60, capital=10000):
    result, df = run_backtest("ma_cross", days, capital)
    eq_df = pd.DataFrame(result.equity_curve)
    if eq_df.empty:
        return {
            "summary": {},
            "risk_metrics": [],
            "drawdown_chart": {},
            "dd_dist_chart": {},
            "return_dist_chart": {},
            "rolling_sharpe_chart": {},
        }

    eq_df["timestamp"] = pd.to_datetime(eq_df["timestamp"])
    eq_df.set_index("timestamp", inplace=True)
    eq_df["returns"] = eq_df["equity"].pct_change()
    eq_df["drawdown"] = (
        (eq_df["equity"] - eq_df["equity"].cummax()) / eq_df["equity"].cummax() * 100
    )
    eq_df["peak"] = eq_df["equity"].cummax()

    daily_returns = eq_df["returns"].dropna().resample("D").sum()
    var_95 = daily_returns.quantile(0.05) if len(daily_returns) > 0 else 0
    cvar_95 = (
        daily_returns[daily_returns <= var_95].mean()
        if len(daily_returns) > 0 and var_95 < 0
        else 0
    )
    volatility = (
        daily_returns.std() * np.sqrt(365) * 100 if len(daily_returns) > 1 else 0
    )
    sortino = (
        (daily_returns.mean() / daily_returns[daily_returns < 0].std() * np.sqrt(365))
        if len(daily_returns[daily_returns < 0]) > 1
        else 0
    )
    calmar = (
        (result.total_return_pct / result.max_drawdown_pct)
        if result.max_drawdown_pct > 0
        else 0
    )

    fig_dd = go.Figure()
    fig_dd.add_trace(
        go.Scatter(
            x=eq_df.index,
            y=eq_df["drawdown"],
            fill="tozeroy",
            fillcolor="rgba(255,71,87,0.2)",
            line=dict(color="#ff4757", width=1.5),
            name="回撤",
        )
    )
    fig_dd.update_layout(
        **DARK_LAYOUT,
        height=400,
        xaxis_title="时间",
        yaxis_title="回撤 (%)",
        margin=DARK_MARGIN,
    )

    fig_dd_hist = go.Figure()
    fig_dd_hist.add_trace(
        go.Histogram(
            x=eq_df["drawdown"].dropna(),
            nbinsx=30,
            marker_color="#ff6b81",
            marker_line_color="#ff4757",
        )
    )
    fig_dd_hist.update_layout(
        **DARK_LAYOUT,
        height=400,
        xaxis_title="回撤 (%)",
        yaxis_title="频次",
        margin=DARK_MARGIN,
    )

    returns = eq_df["returns"].dropna()
    fig_ret = go.Figure()
    if len(returns) > 0:
        fig_ret.add_trace(
            go.Histogram(
                x=returns * 100,
                nbinsx=50,
                marker_color="#4a90d9",
                marker_line_color="#6ab0ff",
            )
        )
        fig_ret.add_vline(
            x=returns.mean() * 100,
            line_dash="dash",
            line_color="#ffa502",
            annotation_text=f"均值: {returns.mean()*100:.3f}%",
        )
        fig_ret.add_vline(x=0, line_dash="dot", line_color="#888")
    fig_ret.update_layout(
        **DARK_LAYOUT,
        height=400,
        xaxis_title="收益率 (%)",
        yaxis_title="频次",
        margin=DARK_MARGIN,
    )

    fig_rs = go.Figure()
    if len(returns) > 30:
        rolling_sharpe = (
            returns.rolling(30).mean() / returns.rolling(30).std() * np.sqrt(365 * 24)
        )
        fig_rs.add_trace(
            go.Scatter(
                x=returns.index[30:],
                y=rolling_sharpe[30:],
                line=dict(color="#ffa502", width=1.5),
                name="滚动夏普",
            )
        )
        fig_rs.add_hline(
            y=1, line_dash="dash", line_color="#00d4aa", annotation_text="夏普=1"
        )
        fig_rs.add_hline(y=0, line_dash="dot", line_color="#888")
    fig_rs.update_layout(
        **DARK_LAYOUT,
        height=400,
        xaxis_title="时间",
        yaxis_title="夏普比率",
        margin=DARK_MARGIN,
    )

    risk_metrics = [
        {"metric": "最大回撤", "value": f"-{result.max_drawdown_pct:.2f}%"},
        {"metric": "VaR (95%)", "value": f"{var_95*100:.2f}%"},
        {"metric": "CVaR / 期望损失 (95%)", "value": f"{cvar_95*100:.2f}%"},
        {"metric": "年化波动率", "value": f"{volatility:.2f}%"},
        {"metric": "夏普比率", "value": f"{result.sharpe_ratio:.2f}"},
        {"metric": "Sortino比率", "value": f"{sortino:.2f}"},
        {"metric": "Calmar比率", "value": f"{calmar:.2f}"},
        {"metric": "日均收益率", "value": f"{daily_returns.mean()*100:.4f}%"},
        {"metric": "日均波动率", "value": f"{daily_returns.std()*100:.4f}%"},
        {"metric": "最大单日亏损", "value": f"{daily_returns.min()*100:.2f}%"},
        {"metric": "最大单日盈利", "value": f"{daily_returns.max()*100:.2f}%"},
        {"metric": "正收益天数占比", "value": f"{(daily_returns > 0).mean()*100:.1f}%"},
    ]

    return {
        "summary": {
            "max_drawdown_pct": round(result.max_drawdown_pct, 2),
            "var_95": round(var_95 * 100, 2),
            "cvar_95": round(cvar_95 * 100, 2),
            "volatility": round(volatility, 2),
        },
        "risk_metrics": risk_metrics,
        "drawdown_chart": fig_to_json(fig_dd),
        "dd_dist_chart": fig_to_json(fig_dd_hist),
        "return_dist_chart": fig_to_json(fig_ret),
        "rolling_sharpe_chart": fig_to_json(fig_rs),
    }


@bp.route("/api/risk")
def api_risk():
    days = validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)
    capital = validate_float_param(
        request.args.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )
    return jsonify(build_risk_data(days, capital))

import plotly.graph_objects as go
from flask import Blueprint, jsonify, request

from analytics import compute_backtest_risk
from dashboard.common import run_backtest
from dashboard.constants import DARK_LAYOUT, DARK_MARGIN, fig_to_json
from dashboard.validators import validate_float_param, validate_int_param

bp = Blueprint("risk", __name__)


def build_risk_data(days=60, capital=10000):
    result, df = run_backtest("ma_cross", days, capital)
    risk = compute_backtest_risk(result)
    if risk is None:
        return {
            "summary": {},
            "risk_metrics": [],
            "drawdown_chart": {},
            "dd_dist_chart": {},
            "return_dist_chart": {},
            "rolling_sharpe_chart": {},
        }

    eq_df = risk["eq_df"]
    returns = risk["returns"]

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
        valid = risk["rolling_valid"]
        fig_rs.add_trace(
            go.Scatter(
                x=valid.index,
                y=valid.values,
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

    return {
        "summary": risk["summary"],
        "risk_metrics": risk["risk_metrics"],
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

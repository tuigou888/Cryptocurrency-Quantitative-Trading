import pandas as pd
import plotly.graph_objects as go
from flask import Blueprint, jsonify, request

from dashboard.constants import DARK_LAYOUT, DARK_MARGIN, fig_to_json, color_pct
from dashboard.services import run_strategy_comparison
from dashboard.validators import validate_float_param, validate_int_param

bp = Blueprint("compare", __name__)


def build_compare_data(days=60, capital=10000):
    results, compare, _ = run_strategy_comparison(days, capital)
    names = [c["name"] for c in compare]
    names_by_id = {c["id"]: c["name"] for c in compare}

    fig_ret = go.Figure(
        go.Bar(
            x=names,
            y=[c["total_return_pct"] for c in compare],
            marker_color=[color_pct(c["total_return_pct"]) for c in compare],
            text=[f"{c['total_return_pct']:+.2f}%" for c in compare],
            textposition="auto",
        )
    )
    fig_ret.update_layout(
        **DARK_LAYOUT, height=350, yaxis_title="收益率 (%)", margin=DARK_MARGIN
    )

    fig_sharpe = go.Figure(
        go.Bar(
            x=names,
            y=[c["sharpe_ratio"] for c in compare],
            marker_color="#4a90d9",
            text=[f"{c['sharpe_ratio']:.2f}" for c in compare],
            textposition="auto",
        )
    )
    fig_sharpe.update_layout(
        **DARK_LAYOUT, height=350, yaxis_title="夏普比率", margin=DARK_MARGIN
    )

    fig_all_eq = go.Figure()
    for sid, r in results.items():
        eq_df = pd.DataFrame(r.equity_curve)
        if not eq_df.empty:
            fig_all_eq.add_trace(
                go.Scatter(
                    x=eq_df["timestamp"],
                    y=eq_df["equity"],
                    name=names_by_id[sid],
                    line=dict(width=2),
                )
            )
    fig_all_eq.add_hline(
        y=capital, line_dash="dash", line_color="#ffa502", annotation_text="初始资金"
    )
    fig_all_eq.update_layout(
        **DARK_LAYOUT,
        height=450,
        xaxis_title="时间",
        yaxis_title="权益 (USDT)",
        margin=DARK_MARGIN,
    )

    fig_wr = go.Figure(
        go.Bar(x=names, y=[c["win_rate"] for c in compare], marker_color="#00d4aa")
    )
    fig_wr.update_layout(
        **DARK_LAYOUT, height=350, yaxis_title="胜率 (%)", margin=DARK_MARGIN
    )

    fig_mdd = go.Figure(
        go.Bar(
            x=names, y=[c["max_drawdown_pct"] for c in compare], marker_color="#ff4757"
        )
    )
    fig_mdd.update_layout(
        **DARK_LAYOUT, height=350, yaxis_title="最大回撤 (%)", margin=DARK_MARGIN
    )

    return {
        "compare": compare,
        "return_chart": fig_to_json(fig_ret),
        "sharpe_chart": fig_to_json(fig_sharpe),
        "equity_chart": fig_to_json(fig_all_eq),
        "winrate_chart": fig_to_json(fig_wr),
        "drawdown_chart": fig_to_json(fig_mdd),
    }


@bp.route("/api/compare")
def api_compare():
    days = validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)
    capital = validate_float_param(
        request.args.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )
    return jsonify(build_compare_data(days, capital))

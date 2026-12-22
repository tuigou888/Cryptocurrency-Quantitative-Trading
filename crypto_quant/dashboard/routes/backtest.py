import numpy as np
import pandas as pd
import plotly.graph_objects as go
from flask import Blueprint, jsonify, request

from dashboard.common import MarketDataUnavailable, run_backtest
from dashboard.constants import (
    DARK_LAYOUT,
    DARK_MARGIN,
    fig_to_json,
    color_pct,
    result_to_metrics,
    trade_to_dict,
)
from dashboard.validators import (
    ValidationError,
    validate_float_param,
    validate_int_param,
    validate_string_param,
)
from strategy.params import StrategyParamError, strategy_kwargs
from strategy.registry import StrategyRegistry

bp = Blueprint("backtest", __name__)


@bp.errorhandler(ValidationError)
def handle_validation_error(error):
    return jsonify({"error": error.message, "field": error.field}), 400


def build_backtest_data(strategy_id, days, capital, commission, slippage, params):
    if strategy_id not in StrategyRegistry.list_ids():
        raise ValidationError("strategy", f"未知策略: {strategy_id}", strategy_id)

    try:
        kwargs = strategy_kwargs(strategy_id, params)
    except StrategyParamError as e:
        raise ValidationError(e.field, str(e), getattr(e, "value", None))

    result, df = run_backtest(
        strategy_id, days, capital,
        commission=commission, slippage=slippage, **kwargs
    )

    eq_df = pd.DataFrame(result.equity_curve)
    fig_eq = go.Figure()
    if not eq_df.empty:
        fig_eq.add_trace(
            go.Scatter(
                x=eq_df["timestamp"],
                y=eq_df["equity"],
                name="权益",
                line=dict(color="#00d4aa", width=2),
                fill="tozeroy",
                fillcolor="rgba(0,212,170,0.08)",
            )
        )
        fig_eq.add_hline(y=capital, line_dash="dash", line_color="#ffa502")
    fig_eq.update_layout(
        **DARK_LAYOUT,
        height=350,
        xaxis_title="时间",
        yaxis_title="权益 (USDT)",
        margin=DARK_MARGIN,
    )

    if not eq_df.empty:
        eq_df["drawdown"] = (
            (eq_df["equity"] - eq_df["equity"].cummax())
            / eq_df["equity"].cummax()
            * 100
        )
        fig_dd = go.Figure()
        fig_dd.add_trace(
            go.Scatter(
                x=eq_df["timestamp"],
                y=eq_df["drawdown"],
                fill="tozeroy",
                fillcolor="rgba(255,71,87,0.15)",
                line=dict(color="#ff4757", width=1.5),
                name="回撤",
            )
        )
        fig_dd.update_layout(
            **DARK_LAYOUT,
            height=350,
            xaxis_title="时间",
            yaxis_title="回撤 (%)",
            margin=DARK_MARGIN,
        )
    else:
        fig_dd = go.Figure()

    trade_pnls = [t.pnl for t in result.trades]
    fig_pnl = go.Figure()
    if trade_pnls:
        cum_pnl = np.cumsum(trade_pnls)
        fig_pnl.add_trace(
            go.Bar(
                x=list(range(1, len(trade_pnls) + 1)),
                y=trade_pnls,
                name="单笔盈亏",
                marker_color=[color_pct(p) for p in trade_pnls],
            )
        )
        fig_pnl.add_trace(
            go.Scatter(
                x=list(range(1, len(cum_pnl) + 1)),
                y=cum_pnl,
                name="累计盈亏",
                line=dict(color="#ffa502", width=2),
                yaxis="y2",
            )
        )
        fig_pnl.update_layout(
            **DARK_LAYOUT,
            height=350,
            yaxis2=dict(overlaying="y", side="right"),
            margin=DARK_MARGIN,
            barmode="group",
        )
    else:
        fig_pnl.update_layout(**DARK_LAYOUT, height=350, margin=DARK_MARGIN)

    fig_dist = go.Figure()
    if trade_pnls:
        fig_dist.add_trace(
            go.Histogram(
                x=trade_pnls,
                nbinsx=20,
                marker_color="#4a90d9",
                marker_line_color="#6ab0ff",
            )
        )
        fig_dist.add_vline(x=0, line_dash="dash", line_color="#ffa502")
        fig_dist.update_layout(
            **DARK_LAYOUT,
            height=350,
            xaxis_title="盈亏 (USDT)",
            yaxis_title="频次",
            margin=DARK_MARGIN,
        )
    else:
        fig_dist.update_layout(**DARK_LAYOUT, height=350, margin=DARK_MARGIN)

    trades_table = [trade_to_dict(t) for t in result.trades]

    return {
        "metrics": result_to_metrics(result),
        "equity_chart": fig_to_json(fig_eq),
        "drawdown_chart": fig_to_json(fig_dd),
        "pnl_chart": fig_to_json(fig_pnl),
        "dist_chart": fig_to_json(fig_dist),
        "trades": trades_table,
    }


@bp.route("/api/backtest", methods=["POST"])
def api_backtest():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({"error": "请求体必须是 JSON 对象", "field": "body"}), 400

    strategy_id = validate_string_param(
        data.get("strategy"), "strategy", default="ma_cross"
    )
    days = validate_int_param(
        data.get("days"), "days", min_val=1, max_val=365, default=60
    )
    capital = validate_float_param(
        data.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )
    commission = validate_float_param(
        data.get("commission"), "commission", min_val=0.0, max_val=0.1, default=0.001
    )
    slippage = validate_float_param(
        data.get("slippage"), "slippage", min_val=0.0, max_val=0.1, default=0.0005
    )
    params = data.get("params")
    if params is None:
        params = {}

    try:
        return jsonify(
            build_backtest_data(
                strategy_id=strategy_id,
                days=days,
                capital=capital,
                commission=commission,
                slippage=slippage,
                params=params,
            )
        )
    except ValidationError:
        raise
    except MarketDataUnavailable as e:
        raise e
    except Exception as e:
        return jsonify({"error": f"回测执行失败: {e}"}), 400

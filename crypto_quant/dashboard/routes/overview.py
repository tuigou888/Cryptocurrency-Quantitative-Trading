import time

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from plotly.subplots import make_subplots
from flask import Blueprint, jsonify, request

from dashboard.common import run_backtest
from dashboard.validators import validate_float_param, validate_int_param
from dashboard.constants import (
    DARK_LAYOUT,
    DARK_MARGIN,
    fig_to_json,
    color_pct,
    result_to_metrics,
)

bp = Blueprint("overview", __name__)

_CACHE = {}
_CACHE_TTL = 300


def get_cached(key, builder, *args, **kwargs):
    now = time.time()
    if key in _CACHE and now - _CACHE[key]["ts"] < _CACHE_TTL:
        return _CACHE[key]["data"]
    data = builder(*args, **kwargs)
    _CACHE[key] = {"data": data, "ts": now}
    return data


def build_overview_data(days=60, capital=10000):
    result, df = run_backtest("ma_cross", days, capital)

    eq_df = pd.DataFrame(result.equity_curve)
    fig_eq = go.Figure()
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
    fig_eq.add_hline(
        y=10000, line_dash="dash", line_color="#ffa502", annotation_text="初始资金"
    )
    fig_eq.update_layout(
        **DARK_LAYOUT,
        height=380,
        xaxis_title="时间",
        yaxis_title="权益 (USDT)",
        margin=DARK_MARGIN,
    )

    sample = df.iloc[::6]
    fig_kline = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.03, row_heights=[0.7, 0.3]
    )
    fig_kline.add_trace(
        go.Candlestick(
            x=sample.index,
            open=sample["open"],
            high=sample["high"],
            low=sample["low"],
            close=sample["close"],
            name="K线",
            increasing_line_color="#00d4aa",
            decreasing_line_color="#ff4757",
        ),
        row=1,
        col=1,
    )
    fig_kline.add_trace(
        go.Bar(x=sample.index, y=sample["volume"], name="成交量", marker_color="#4a4a6a"),
        row=2,
        col=1,
    )
    fig_kline.update_layout(
        **DARK_LAYOUT,
        height=380,
        xaxis_rangeslider_visible=False,
        margin=DARK_MARGIN,
    )

    monthly_data = []
    if not eq_df.empty and len(eq_df) > 24:
        eq_df["month"] = pd.to_datetime(eq_df["timestamp"]).dt.to_period("M")
        monthly = eq_df.groupby("month").agg(
            start=("equity", "first"), end=("equity", "last")
        )
        monthly["pct"] = (monthly["end"] - monthly["start"]) / monthly["start"] * 100
        monthly = monthly.reset_index()
        monthly["label"] = monthly["month"].astype(str)
        colors = [color_pct(r) for r in monthly["pct"]]
        fig_month = go.Figure(
            go.Bar(
                x=monthly["label"],
                y=monthly["pct"],
                marker_color=colors,
                text=[f"{r:+.1f}%" for r in monthly["pct"]],
                textposition="auto",
            )
        )
        fig_month.update_layout(
            **DARK_LAYOUT,
            height=380,
            xaxis_title="月份",
            yaxis_title="收益率 (%)",
            margin=DARK_MARGIN,
        )
    else:
        fig_month = go.Figure()
        fig_month.update_layout(**DARK_LAYOUT, height=380, margin=DARK_MARGIN)

    return {
        "metrics": result_to_metrics(result),
        "equity_chart": fig_to_json(fig_eq),
        "kline_chart": fig_to_json(fig_kline),
        "monthly_chart": fig_to_json(fig_month),
    }


@bp.route("/api/overview")
def api_overview():
    days = validate_int_param(request.args.get("days"), "days", min_val=1, max_val=365, default=60)
    capital = validate_float_param(
        request.args.get("capital"), "capital", min_val=100.0, max_val=10000000.0, default=10000
    )
    if (days, capital) == (60, 10000):
        return jsonify(get_cached("overview", build_overview_data))
    return jsonify(build_overview_data(days, capital))

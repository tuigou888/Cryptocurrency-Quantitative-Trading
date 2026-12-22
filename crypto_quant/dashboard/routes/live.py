import pandas as pd
import plotly.graph_objects as go
from flask import Blueprint, jsonify, request

from config.settings import settings
from dashboard.common import run_backtest
from dashboard.constants import DARK_LAYOUT, DARK_MARGIN, fig_to_json
from dashboard.validators import ValidationError, validate_string_param
from strategy.registry import StrategyRegistry

bp = Blueprint("live", __name__)


@bp.route("/api/live")
def api_live():
    strategy_id = validate_string_param(
        request.args.get("strategy"),
        "strategy",
        allowed_values=StrategyRegistry.list_ids(),
        default="ma_cross",
    )
    result, df = run_backtest(strategy_id, 7, 10000)

    sample = df.iloc[::2]
    fig_price = go.Figure()
    fig_price.add_trace(
        go.Scatter(
            x=sample.index,
            y=sample["close"],
            line=dict(color="#00d4aa", width=2),
            name="价格",
        )
    )
    fig_price.update_layout(
        **DARK_LAYOUT,
        height=400,
        xaxis_title="时间",
        yaxis_title="价格 (USDT)",
        margin=DARK_MARGIN,
    )

    trades = []
    for i, t in enumerate(result.trades[-10:]):
        trades.append(
            {
                "id": i + 1,
                "side": t.side,
                "entry_price": round(t.entry_price, 2),
                "exit_price": round(t.exit_price, 2),
                "pnl": round(t.pnl, 2),
                "pnl_pct": round(t.pnl_pct, 2),
            }
        )

    risk_config = settings.risk
    return jsonify(
        {
            "metrics": {
                "final_capital": round(result.final_capital, 2),
                "total_return_pct": round(result.total_return_pct, 2),
                "sharpe_ratio": round(result.sharpe_ratio, 2),
                "total_trades": result.total_trades,
            },
            "price_chart": fig_to_json(fig_price),
            "trades": trades,
            "risk_config": {
                "max_position_size_pct": f"{risk_config.get('max_position_size_pct', 0):.0%}",
                "stop_loss_pct": f"{risk_config.get('stop_loss_pct', 0):.1%}",
                "max_drawdown_pct": f"{risk_config.get('max_drawdown_pct', 0):.1%}",
                "max_daily_loss_pct": f"{risk_config.get('max_daily_loss_pct', 0):.1%}",
            },
        }
    )

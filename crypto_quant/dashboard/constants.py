"""Shared constants and helper functions for dashboard route files."""

import math
import json
from typing import TYPE_CHECKING

import plotly
import plotly.io as pio

if TYPE_CHECKING:
    from plotly.graph_objs import Figure

# ---------------------------------------------------------------------------
# Plotly dark theme layout presets
# ---------------------------------------------------------------------------

DARK_LAYOUT = dict(
    template="plotly_dark",
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    font=dict(color="#e2e8f0", family="Inter, sans-serif"),
)

DARK_MARGIN = dict(l=60, r=20, t=40, b=40)


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


def fig_to_json(fig: "Figure") -> dict:
    """Convert a Plotly Figure to a JSON-serialisable dict."""
    return json.loads(pio.to_json(fig))


def color_pct(value: float) -> str:
    """Return a colour hex string based on whether *value* is positive."""
    return "#00d4aa" if value >= 0 else "#ff4757"


def finite_round(value: float, digits: int = 2):
    """Represent undefined chart values as JSON null while preserving the time axis."""
    return round(value, digits) if math.isfinite(value) else None


def result_to_metrics(result) -> dict:
    """Build a standardised metrics dict from a backtest result object."""
    return {
        "total_return_pct": round(result.total_return_pct, 2),
        "sharpe_ratio": round(result.sharpe_ratio, 2),
        "max_drawdown_pct": round(result.max_drawdown_pct, 2),
        "win_rate": round(result.win_rate, 1),
        "profit_factor": finite_round(result.profit_factor),
        "total_trades": result.total_trades,
        "avg_profit": round(result.avg_profit, 2),
        "avg_loss": round(result.avg_loss, 2),
        "initial_capital": round(result.initial_capital, 2),
        "final_capital": round(result.final_capital, 2),
        "winning_trades": result.winning_trades,
        "losing_trades": result.losing_trades,
        "total_return": round(result.total_return, 2),
        "max_drawdown": round(result.max_drawdown, 2),
    }


def trade_to_dict(trade) -> dict:
    """Serialise a trade object to a JSON-serialisable dict."""
    entry_time = trade.entry_time
    exit_time = trade.exit_time
    return {
        "entry_time": entry_time.isoformat() if hasattr(entry_time, "isoformat") else str(entry_time),
        "exit_time": exit_time.isoformat() if hasattr(exit_time, "isoformat") else str(exit_time),
        "symbol": trade.symbol,
        "side": trade.side,
        "entry_price": round(trade.entry_price, 2),
        "exit_price": round(trade.exit_price, 2),
        "amount": round(trade.amount, 6),
        "pnl": round(trade.pnl, 2),
        "pnl_pct": round(trade.pnl_pct, 2),
        "commission": round(trade.commission, 2),
    }

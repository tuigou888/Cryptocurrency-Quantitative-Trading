"""Shared dashboard services that run strategy comparisons once per request."""

from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from backtest.engine import BacktestEngine, BacktestResult
from config.constants import TradingConstants
from dashboard.constants import finite_round
from strategy.registry import StrategyRegistry


def run_strategy_comparison(
    days: int = 60,
    capital: float = 10000,
    df: Optional[pd.DataFrame] = None,
) -> Tuple[Dict[str, BacktestResult], List[Dict[str, Any]], pd.DataFrame]:
    """Run every registered strategy on the same market data and return rows."""
    if df is None:
        from dashboard.common import fetch_real_market_data

        df = fetch_real_market_data(days)

    strategies = StrategyRegistry.list_all()
    results: Dict[str, BacktestResult] = {}
    for sid, info in strategies.items():
        strategy = info["cls"]()
        strategy.set_param("symbol", TradingConstants.DEFAULT_SYMBOL)
        engine = BacktestEngine(strategy, df.copy(), initial_capital=capital)
        results[sid] = engine.run()

    compare_rows: List[Dict[str, Any]] = []
    for sid, result in results.items():
        info = StrategyRegistry.get_info(sid) or strategies.get(sid) or {}
        compare_rows.append({
            "id": sid,
            "name": info.get("name", sid),
            "total_return_pct": round(result.total_return_pct, 2),
            "sharpe_ratio": round(result.sharpe_ratio, 2),
            "max_drawdown_pct": round(result.max_drawdown_pct, 2),
            "win_rate": round(result.win_rate, 1),
            "profit_factor": finite_round(result.profit_factor),
            "total_trades": result.total_trades,
            "winning_trades": result.winning_trades,
            "losing_trades": result.losing_trades,
            "avg_profit": round(result.avg_profit, 2),
            "avg_loss": round(result.avg_loss, 2),
        })
    return results, compare_rows, df

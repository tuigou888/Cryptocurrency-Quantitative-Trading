import logging
from typing import Tuple
import ccxt
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

from strategy.registry import StrategyRegistry
from strategy.ma_cross import MACrossStrategy  # noqa: F401 - triggers auto-registration
from strategy.rsi import RSIStrategy  # noqa: F401
from strategy.grid import GridStrategy  # noqa: F401
from strategy.macd import MACDStrategy  # noqa: F401
from backtest.engine import BacktestEngine, BacktestResult
from config.constants import TradingConstants
from exchange.ccxt_connector import ExchangeFactory


class MarketDataUnavailable(Exception):
    """Public candles could not be loaded."""


def _bars_per_day(timeframe: str) -> float:
    """Return the number of OHLCV bars per day for a trading timeframe."""
    mapping = {
        "1m": 1440,
        "3m": 480,
        "5m": 288,
        "15m": 96,
        "30m": 48,
        "1h": 24,
        "2h": 12,
        "4h": 6,
        "6h": 4,
        "12h": 2,
        "1d": 1,
        "1w": 1 / 7,
    }
    return mapping.get(timeframe, 24)


def fetch_real_market_data(days=60, symbol=TradingConstants.DEFAULT_SYMBOL, timeframe="1h"):
    try:
        connector = ExchangeFactory.create_public("binance")
        try:
            # Derive the bar count from the requested timeframe instead of
            # assuming hourly candles. Cap at 10000 bars (10 pagination calls)
            # so huge requests stay bounded.
            limit = max(1, min(int(days * _bars_per_day(timeframe)), 10000))
            candles = connector.get_ohlcv(symbol, timeframe, limit=limit)
        finally:
            connector.exchange.close()
        if not candles:
            raise ValueError("Empty OHLCV response")
    except (ccxt.BaseError, ValueError) as e:
        logger.warning("Market data unavailable: %s", type(e).__name__)
        raise MarketDataUnavailable from e

    df = pd.DataFrame([
        {
            "timestamp": c.timestamp,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
    ])
    df.set_index("timestamp", inplace=True)
    logger.info(f"Fetched {len(df)} real bars from Binance for {symbol} {timeframe}")
    return df


def generate_sample_data(days: int = 60) -> pd.DataFrame:
    np.random.seed(42)
    periods = days * 24
    dates = pd.date_range(end=pd.Timestamp.now(), periods=periods, freq="1h")
    price = 40000
    prices = []
    for _ in range(periods):
        price *= (1 + np.random.normal(0.0001, 0.008))
        prices.append(price)
    return pd.DataFrame({
        "open": [p * (1 + np.random.uniform(-0.002, 0.002)) for p in prices],
        "high": [p * (1 + abs(np.random.normal(0, 0.005))) for p in prices],
        "low": [p * (1 - abs(np.random.normal(0, 0.005))) for p in prices],
        "close": prices,
        "volume": [np.random.uniform(100, 2000) for _ in range(periods)],
    }, index=dates)


def run_backtest(strategy_id: str, days: int = 60, capital: float = 10000,
                 commission=None, slippage=None, **kwargs) -> Tuple[BacktestResult, pd.DataFrame]:
    df = fetch_real_market_data(days)
    info = StrategyRegistry.get_info(strategy_id)
    if not info:
        raise ValueError(f"Strategy '{strategy_id}' not found")
    strat = info["cls"](**kwargs)
    strat.set_param("symbol", TradingConstants.DEFAULT_SYMBOL)
    engine = BacktestEngine(
        strat, df, initial_capital=capital,
        commission=commission, slippage=slippage,
    )
    return engine.run(), df

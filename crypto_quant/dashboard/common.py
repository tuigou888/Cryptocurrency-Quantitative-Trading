import logging
from datetime import datetime
from typing import Optional, Tuple
import ccxt
import pandas as pd

logger = logging.getLogger(__name__)

from strategy.registry import StrategyRegistry
from strategy.ma_cross import MACrossStrategy  # noqa: F401 - triggers auto-registration
from strategy.rsi import RSIStrategy  # noqa: F401
from strategy.grid import GridStrategy  # noqa: F401
from strategy.macd import MACDStrategy  # noqa: F401
from backtest.engine import BacktestEngine, BacktestResult
from config.constants import TradingConstants
from config.settings import settings
from exchange.base import MarketType
from exchange.ccxt_connector import ExchangeFactory
from dashboard.cache import chart_cache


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


def market_data_exchange() -> str:
    """Return the exchange used for public market data (defaults to OKX)."""
    return (
        settings.trading.get("default_exchange")
        or TradingConstants.DEFAULT_EXCHANGE
    )


MARKET_DATA_FAILURE_TTL = 15  # avoid re-blocking every page while upstream is down


def fetch_real_market_data(days=60, symbol=TradingConstants.DEFAULT_SYMBOL, timeframe="1h"):
    # Derive the bar count from the requested timeframe instead of assuming
    # hourly candles. Cap at 10000 bars so huge requests stay bounded.
    limit = max(1, min(int(days * _bars_per_day(timeframe)), 10000))
    exchange_id = market_data_exchange()
    cache_key = f"market_df:{exchange_id}:{symbol}:{timeframe}:{limit}"
    cached = chart_cache.get(cache_key)
    if cached is not None:
        return cached.copy()

    # A recent failure short-circuits so switching pages during an upstream
    # outage does not pay the network timeout for every request.
    failure_key = f"market_df_fail:{exchange_id}"
    if chart_cache.get(failure_key):
        raise MarketDataUnavailable

    try:
        connector = ExchangeFactory.create_public(exchange_id, MarketType.SPOT)
        candles = connector.get_ohlcv(symbol, timeframe, limit=limit)
        if not candles:
            raise ValueError("Empty OHLCV response")
    except (ccxt.BaseError, ValueError, RuntimeError) as e:
        logger.warning("Market data unavailable: %s", type(e).__name__)
        chart_cache.set(failure_key, True, ttl=MARKET_DATA_FAILURE_TTL)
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
    chart_cache.set(cache_key, df)
    logger.info(
        f"Fetched {len(df)} real bars from {exchange_id.upper()} for {symbol} {timeframe}"
    )
    return df


def market_data_source(
    df: Optional[pd.DataFrame] = None,
    symbol: str = TradingConstants.DEFAULT_SYMBOL,
    timeframe: str = "1h",
) -> dict:
    """Return provenance metadata for public market candles (OKX by default)."""
    exchange_id = market_data_exchange()
    meta = {
        "type": "market",
        "exchange": exchange_id,
        "exchange_name": exchange_id.upper(),
        "symbol": symbol,
        "timeframe": timeframe,
        "fetched_at": datetime.now().isoformat(),
    }
    if df is not None and not df.empty:
        meta["bars"] = int(len(df))
        first = df.index[0]
        last = df.index[-1]
        meta["start"] = str(first.isoformat() if hasattr(first, "isoformat") else first)
        meta["end"] = str(last.isoformat() if hasattr(last, "isoformat") else last)
    return meta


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

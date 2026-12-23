import time
from datetime import datetime
from typing import Optional

import pandas as pd

from exchange.base import OHLCV, MarketType
from exchange.ccxt_connector import ExchangeFactory
from data.storage import DataStorage
from config.constants import TradingConstants
from utils.logger import logger


class DataManager:
    def __init__(self, storage: DataStorage = None):
        self.storage = storage or DataStorage()
        self._last_error: Optional[Exception] = None
        self._last_error_time: Optional[datetime] = None

    @property
    def last_error(self) -> Optional[Exception]:
        """Return the last error that occurred during data operations."""
        return self._last_error

    def is_healthy(self) -> bool:
        """Check if data source is accessible."""
        try:
            connector = ExchangeFactory.create_public(
                TradingConstants.DEFAULT_EXCHANGE, MarketType.SPOT
            )
            connector.get_ticker(TradingConstants.DEFAULT_SYMBOL)
            self._last_error = None
            return True
        except Exception as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.warning(f"DataManager health check failed: {e}")
            return False

    @staticmethod
    def _create_connector(exchange_id: str, market_type: MarketType,
                          config_id: Optional[str] = None):
        if config_id:
            return ExchangeFactory.create_from_config(config_id)
        return ExchangeFactory.create(exchange_id, market_type)

    @staticmethod
    def _create_market_connector(exchange_id: str, market_type: MarketType,
                                 config_id: Optional[str] = None):
        """Create a connector for public market data.

        Public OHLCV endpoints do not need credentials, so prefer the shared
        public connector. This keeps live quotes working even when the private
        API key is expired, IP-restricted or lacks permissions. Fall back to
        the configured connector only if the public endpoint is unavailable.
        """
        try:
            return ExchangeFactory.create_public(exchange_id, market_type)
        except Exception as e:
            logger.warning(f"Public market connector unavailable for {exchange_id}: {e}")
            if config_id:
                return ExchangeFactory.create_from_config(config_id)
            return ExchangeFactory.create(exchange_id, market_type)

    def fetch_and_store(self, exchange_id: str, symbol: str, timeframe: str = "1h",
                        limit: int = 500, market_type: MarketType = MarketType.SPOT,
                        config_id: Optional[str] = None) -> pd.DataFrame:
        try:
            connector = self._create_connector(exchange_id, market_type, config_id)
            candles = connector.get_ohlcv(symbol, timeframe, limit)

            if candles:
                self.storage.save_ohlcv(candles, exchange_id, symbol, timeframe)
                logger.info(f"Fetched and stored {len(candles)} candles: {exchange_id}/{symbol}/{timeframe}")

            self._last_error = None
            return self._candles_to_dataframe(candles)

        except ConnectionError as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.warning(f"Network error fetching data for {symbol}: {e}, returning cached data")
            try:
                return self.storage.load_ohlcv(exchange_id, symbol, timeframe)
            except Exception:
                return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        except Exception as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.error(f"Error in fetch_and_store for {symbol}: {e}")
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    def get_historical_data(self, exchange_id: str, symbol: str, timeframe: str = "1h",
                            start: Optional[datetime] = None, end: Optional[datetime] = None,
                            market_type: MarketType = MarketType.SPOT,
                            config_id: Optional[str] = None) -> pd.DataFrame:
        try:
            df = self.storage.load_ohlcv(exchange_id, symbol, timeframe, start, end)

            if df.empty:
                logger.info(f"No cached data found, fetching from exchange...")
                df = self.fetch_and_store(
                    exchange_id, symbol, timeframe, market_type=market_type,
                    config_id=config_id,
                )

            self._last_error = None
            return df

        except ConnectionError as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.warning(f"Network error loading historical data for {symbol}: {e}")
            try:
                return self.storage.load_ohlcv(exchange_id, symbol, timeframe)
            except Exception:
                return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        except Exception as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.error(f"Error in get_historical_data for {symbol}: {e}")
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    def get_latest_candles(self, exchange_id: str, symbol: str, timeframe: str = "1h",
                           limit: int = 100, market_type: MarketType = MarketType.SPOT,
                           config_id: Optional[str] = None,
                           allow_stale_fallback: bool = False) -> pd.DataFrame:
        """Fetch the latest candles from the exchange.

        By default a failed fetch returns an empty frame instead of silently
        falling back to cached history: trading on stale prices is more
        dangerous than skipping a tick. Callers that only render charts may
        opt into ``allow_stale_fallback=True``.
        """
        try:
            connector = self._create_market_connector(exchange_id, market_type, config_id)
            candles = connector.get_ohlcv(symbol, timeframe, limit)
            self._last_error = None
            return self._candles_to_dataframe(candles)

        except ConnectionError as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.warning(f"Network error fetching latest candles for {symbol}: {e}")
            if allow_stale_fallback:
                try:
                    return self.storage.load_ohlcv(exchange_id, symbol, timeframe)
                except Exception:
                    pass
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        except Exception as e:
            self._last_error = e
            self._last_error_time = datetime.now()
            logger.error(f"Error in get_latest_candles for {symbol}: {e}")
            if allow_stale_fallback:
                try:
                    return self.storage.load_ohlcv(exchange_id, symbol, timeframe)
                except Exception:
                    pass
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    @staticmethod
    def _candles_to_dataframe(candles: list) -> pd.DataFrame:
        if not candles:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        data = {
            "open": [c.open for c in candles],
            "high": [c.high for c in candles],
            "low": [c.low for c in candles],
            "close": [c.close for c in candles],
            "volume": [c.volume for c in candles],
        }
        index = [c.timestamp for c in candles]
        df = pd.DataFrame(data, index=index)
        df.index.name = "timestamp"
        return df

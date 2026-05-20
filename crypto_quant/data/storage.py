import os
import csv
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

import pandas as pd

from exchange.base import OHLCV, Ticker
from config.settings import settings
from config import DATA_DIR
from utils.logger import logger
from data.validator import DataValidator


class StorageError(Exception):
    """Raised when a storage operation fails critically."""

    def __init__(self, message: str, original_error: Optional[Exception] = None):
        self.original_error = original_error
        super().__init__(message)


class DataStorage:
    def __init__(self, storage_type: str = None, sqlite_path: str = None, csv_path: str = None):
        data_config = settings.data
        self.storage_type = storage_type or data_config.get("storage_type", "sqlite")
        self.sqlite_path = sqlite_path or data_config.get("sqlite_path", "data/trading.db")
        self.csv_path = csv_path or data_config.get("csv_path", "data/csv")

        if not Path(self.sqlite_path).is_absolute():
            self.sqlite_path = str(DATA_DIR.parent / self.sqlite_path)
        if not Path(self.csv_path).is_absolute():
            self.csv_path = str(DATA_DIR.parent / self.csv_path)

        Path(self.csv_path).mkdir(parents=True, exist_ok=True)
        Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = None
        self._local = threading.local()
        self._batch_size = 1000
        self._pending_candles = []
        self._pending_meta = {}
        self._last_error: Optional[Exception] = None
        if self.storage_type == "sqlite":
            self._init_sqlite()

    def _get_connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, 'connection', None)
        if conn is None:
            conn = sqlite3.connect(self.sqlite_path)
            conn.execute("PRAGMA journal_mode=WAL")
            self._local.connection = conn
        return conn

    def _close_connection(self):
        conn = getattr(self._local, 'connection', None)
        if conn:
            conn.close()
            self._local.connection = None
        if self._connection:
            self._connection.close()
            self._connection = None

    def is_healthy(self) -> bool:
        """Check if SQLite connection is accessible."""
        try:
            conn = self._get_connection()
            conn.execute("SELECT 1")
            self._last_error = None
            return True
        except Exception as e:
            self._last_error = e
            logger.warning(f"DataStorage health check failed: {e}")
            return False

    def _init_sqlite(self):
        conn = self._get_connection()
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS ohlcv (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exchange TEXT NOT NULL,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume REAL,
                UNIQUE(exchange, symbol, timeframe, timestamp)
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS tickers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exchange TEXT NOT NULL,
                symbol TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                last REAL,
                bid REAL,
                ask REAL,
                high REAL,
                low REAL,
                volume REAL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exchange TEXT NOT NULL,
                symbol TEXT NOT NULL,
                order_id TEXT,
                side TEXT,
                price REAL,
                amount REAL,
                cost REAL,
                timestamp TEXT,
                strategy TEXT
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup ON ohlcv(exchange, symbol, timeframe, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_tickers_lookup ON tickers(exchange, symbol, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_trades_lookup ON trades(exchange, symbol, timestamp)")
        conn.commit()

    def save_ohlcv(self, candles: list[OHLCV], exchange: str, symbol: str, timeframe: str) -> None:
        if not candles:
            return

        # Validate data before saving
        df = pd.DataFrame({
            'open': [c.open for c in candles],
            'high': [c.high for c in candles],
            'low': [c.low for c in candles],
            'close': [c.close for c in candles],
            'volume': [c.volume for c in candles],
        }, index=[c.timestamp for c in candles])
        valid, errors = DataValidator.validate_ohlcv(df)
        if not valid:
            logger.warning(f"Invalid OHLCV data for {exchange}/{symbol}/{timeframe}: {errors}")

        if self.storage_type == "sqlite":
            self._pending_meta = {"exchange": exchange, "symbol": symbol, "timeframe": timeframe}
            self._pending_candles.extend(candles)

            if len(self._pending_candles) >= self._batch_size:
                self.flush_pending()
        else:
            self._save_ohlcv_csv(candles, exchange, symbol, timeframe)

    def flush_pending(self) -> None:
        if self._pending_candles and self._pending_meta:
            self._do_save_ohlcv_sqlite(
                self._pending_candles,
                self._pending_meta["exchange"],
                self._pending_meta["symbol"],
                self._pending_meta["timeframe"]
            )
            self._pending_candles = []

    def _do_save_ohlcv_sqlite(self, candles: list[OHLCV], exchange: str, symbol: str, timeframe: str) -> None:
        max_retries = 3
        retry_delay = 0.1

        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                c = conn.cursor()
                data = [
                    (
                        exchange, symbol, timeframe,
                        candle.timestamp.isoformat(),
                        candle.open, candle.high, candle.low, candle.close, candle.volume,
                    )
                    for candle in candles
                ]
                c.executemany("""
                    INSERT OR REPLACE INTO ohlcv (exchange, symbol, timeframe, timestamp, open, high, low, close, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, data)
                conn.commit()
                logger.debug(f"Saved {len(candles)} candles to SQLite for {exchange}/{symbol}/{timeframe}")
                self._last_error = None
                return

            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    logger.warning(f"Database locked, retry {attempt + 1}/{max_retries} for {symbol}")
                    time.sleep(retry_delay * (attempt + 1))
                    continue
                self._last_error = e
                logger.error(f"SQLite error saving OHLCV for {symbol}: {e}")
                raise StorageError(f"Failed to save OHLCV data: {e}", original_error=e)

            except OSError as e:
                self._last_error = e
                logger.critical(f"Disk error saving OHLCV for {symbol}: {e}")
                raise StorageError(f"Disk error while saving OHLCV data: {e}", original_error=e)

            except PermissionError as e:
                self._last_error = e
                logger.critical(f"Permission error saving OHLCV for {symbol}: {e}")
                raise StorageError(f"Permission denied while saving OHLCV data: {e}", original_error=e)

    def _save_ohlcv_csv(self, candles: list[OHLCV], exchange: str, symbol: str, timeframe: str) -> None:
        try:
            filename = f"{exchange}_{symbol.replace('/', '_')}_{timeframe}.csv"
            filepath = Path(self.csv_path) / filename
            file_exists = filepath.exists()

            with open(filepath, "a", newline="") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(["timestamp", "open", "high", "low", "close", "volume"])
                for candle in candles:
                    writer.writerow([
                        candle.timestamp.isoformat(),
                        candle.open, candle.high, candle.low, candle.close, candle.volume,
                    ])
            logger.debug(f"Saved {len(candles)} candles to CSV: {filepath}")
            self._last_error = None

        except OSError as e:
            self._last_error = e
            logger.critical(f"Disk error saving CSV for {symbol}: {e}")
            raise StorageError(f"Disk error while saving CSV data: {e}", original_error=e)

        except PermissionError as e:
            self._last_error = e
            logger.critical(f"Permission error saving CSV for {symbol}: {e}")
            raise StorageError(f"Permission denied while saving CSV data: {e}", original_error=e)

    def load_ohlcv(self, exchange: str, symbol: str, timeframe: str,
                   start: Optional[datetime] = None, end: Optional[datetime] = None) -> pd.DataFrame:
        if self.storage_type == "sqlite":
            return self._load_ohlcv_sqlite(exchange, symbol, timeframe, start, end)
        else:
            return self._load_ohlcv_csv(exchange, symbol, timeframe, start, end)

    def _load_ohlcv_sqlite(self, exchange: str, symbol: str, timeframe: str,
                           start: Optional[datetime], end: Optional[datetime]) -> pd.DataFrame:
        try:
            conn = self._get_connection()
            query = "SELECT timestamp, open, high, low, close, volume FROM ohlcv WHERE exchange=? AND symbol=? AND timeframe=?"
            params: List[Any] = [exchange, symbol, timeframe]

            if start:
                query += " AND timestamp >= ?"
                params.append(start.isoformat())
            if end:
                query += " AND timestamp <= ?"
                params.append(end.isoformat())

            query += " ORDER BY timestamp ASC"
            df = pd.read_sql_query(query, conn, params=params)

            if not df.empty:
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                df.set_index("timestamp", inplace=True)
            self._last_error = None
            return df

        except sqlite3.OperationalError as e:
            self._last_error = e
            logger.error(f"SQLite error loading OHLCV for {symbol}: {e}")
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        except Exception as e:
            self._last_error = e
            logger.error(f"Error loading OHLCV from SQLite for {symbol}: {e}")
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    def _load_ohlcv_csv(self, exchange: str, symbol: str, timeframe: str,
                        start: Optional[datetime], end: Optional[datetime]) -> pd.DataFrame:
        try:
            filename = f"{exchange}_{symbol.replace('/', '_')}_{timeframe}.csv"
            filepath = Path(self.csv_path) / filename

            if not filepath.exists():
                return pd.DataFrame()

            df = pd.read_csv(filepath)
            if df.empty:
                return df

            df["timestamp"] = pd.to_datetime(df["timestamp"])
            df.set_index("timestamp", inplace=True)

            if start:
                df = df[df.index >= start]
            if end:
                df = df[df.index <= end]
            self._last_error = None
            return df

        except Exception as e:
            self._last_error = e
            logger.error(f"Error loading OHLCV from CSV for {symbol}: {e}")
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

    def save_trade(self, exchange: str, symbol: str, order_id: str, side: str,
                   price: float, amount: float, cost: float, strategy: str = "") -> None:
        if self.storage_type != "sqlite":
            return

        max_retries = 3
        retry_delay = 0.1

        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                c = conn.cursor()
                c.execute("""
                    INSERT INTO trades (exchange, symbol, order_id, side, price, amount, cost, timestamp, strategy)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (exchange, symbol, order_id, side, price, amount, cost, datetime.now().isoformat(), strategy))
                conn.commit()
                self._last_error = None
                return

            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() and attempt < max_retries - 1:
                    logger.warning(f"Database locked, retry {attempt + 1}/{max_retries} for trade save")
                    time.sleep(retry_delay * (attempt + 1))
                    continue
                self._last_error = e
                logger.error(f"SQLite error saving trade for {symbol}: {e}")
                raise StorageError(f"Failed to save trade: {e}", original_error=e)

            except OSError as e:
                self._last_error = e
                logger.critical(f"Disk error saving trade for {symbol}: {e}")
                raise StorageError(f"Disk error while saving trade: {e}", original_error=e)

            except PermissionError as e:
                self._last_error = e
                logger.critical(f"Permission error saving trade for {symbol}: {e}")
                raise StorageError(f"Permission denied while saving trade: {e}", original_error=e)

    def __del__(self):
        self.flush_pending()
        self._close_connection()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.flush_pending()
        self._close_connection()
        return False

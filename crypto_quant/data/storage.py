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
                strategy TEXT,
                contracts REAL,
                status TEXT DEFAULT 'filled',
                config_id TEXT,
                pnl REAL,
                pnl_pct REAL
            )
        """)
        trade_columns = {row[1] for row in c.execute("PRAGMA table_info(trades)")}
        if "contracts" not in trade_columns:
            c.execute("ALTER TABLE trades ADD COLUMN contracts REAL")
        if "status" not in trade_columns:
            c.execute("ALTER TABLE trades ADD COLUMN status TEXT DEFAULT 'filled'")
        if "config_id" not in trade_columns:
            c.execute("ALTER TABLE trades ADD COLUMN config_id TEXT")
        if "pnl" not in trade_columns:
            c.execute("ALTER TABLE trades ADD COLUMN pnl REAL")
        if "pnl_pct" not in trade_columns:
            c.execute("ALTER TABLE trades ADD COLUMN pnl_pct REAL")
        c.execute("""
            CREATE TABLE IF NOT EXISTS equity_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_id TEXT,
                timestamp TEXT NOT NULL,
                total_equity REAL,
                available_balance REAL,
                unrealized_pnl REAL,
                position_value REAL,
                initial_equity REAL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS position_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_id TEXT,
                symbol TEXT NOT NULL,
                side TEXT,
                size REAL,
                entry_price REAL,
                mark_price REAL,
                unrealized_pnl REAL,
                leverage INTEGER DEFAULT 1,
                updated_at TEXT
            )
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup ON ohlcv(exchange, symbol, timeframe, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_tickers_lookup ON tickers(exchange, symbol, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_trades_lookup ON trades(exchange, symbol, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_equity_config_ts ON equity_snapshots(config_id, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_positions_config ON position_snapshots(config_id)")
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
                   price: float, amount: float, cost: float, strategy: str = "",
                   contracts: Optional[float] = None, status: str = "filled",
                   config_id: Optional[str] = None,
                   pnl: Optional[float] = None, pnl_pct: Optional[float] = None) -> None:
        if self.storage_type != "sqlite":
            return

        max_retries = 3
        retry_delay = 0.1

        for attempt in range(max_retries):
            try:
                conn = self._get_connection()
                c = conn.cursor()
                c.execute("""
                    INSERT INTO trades
                        (exchange, symbol, order_id, side, price, amount, cost, timestamp,
                         strategy, contracts, status, config_id, pnl, pnl_pct)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (exchange, symbol, order_id, side, price, amount, cost,
                      datetime.now().isoformat(), strategy, contracts, status, config_id,
                      pnl, pnl_pct))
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

    def get_trade_history(self, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        """Return persisted order/trade records, newest first."""
        if self.storage_type != "sqlite":
            return {"trades": [], "total": 0}

        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        try:
            conn = self._get_connection()
            c = conn.cursor()
            total = c.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
            rows = c.execute(
                """
                SELECT id, exchange, symbol, order_id, side, price, amount, cost,
                       timestamp, strategy, contracts, status, config_id, pnl, pnl_pct
                FROM trades
                ORDER BY timestamp DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.error(f"Error loading trade history: {e}")
            return {"trades": [], "total": 0}

        trades = []
        for row in rows:
            (
                row_id, exchange, symbol, order_id, side, price, amount, cost,
                timestamp, strategy, contracts, status, config_id, pnl, pnl_pct,
            ) = row
            trades.append({
                "id": order_id or f"db-{row_id}",
                "time": timestamp or "",
                "side": side or "",
                "symbol": symbol or "",
                "exchange": exchange or "",
                "price": float(price or 0),
                "amount": float(amount or 0),
                "contracts": float(contracts) if contracts is not None else None,
                "cost": float(cost or 0),
                "status": status or "filled",
                "reason": strategy or "",
                "config_id": config_id,
                "pnl": float(pnl) if pnl is not None else None,
                "pnl_pct": float(pnl_pct) if pnl_pct is not None else None,
            })
        return {"trades": trades, "total": int(total)}

    # ------------------------------------------------------------------
    # Equity / position snapshots for the dashboard
    # ------------------------------------------------------------------

    def save_equity_snapshot(self, config_id: Optional[str], total_equity: float,
                             available_balance: float = 0.0, unrealized_pnl: float = 0.0,
                             position_value: float = 0.0,
                             initial_equity: Optional[float] = None) -> None:
        """Persist an account equity snapshot used by the home dashboard."""
        if self.storage_type != "sqlite":
            return
        try:
            conn = self._get_connection()
            conn.execute(
                """
                INSERT INTO equity_snapshots
                    (config_id, timestamp, total_equity, available_balance,
                     unrealized_pnl, position_value, initial_equity)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    config_id,
                    datetime.now().isoformat(),
                    float(total_equity or 0),
                    float(available_balance or 0),
                    float(unrealized_pnl or 0),
                    float(position_value or 0),
                    float(initial_equity) if initial_equity is not None else None,
                ),
            )
            conn.commit()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to save equity snapshot: {e}")

    def get_latest_equity_config_id(self) -> Optional[str]:
        """Return the config_id of the most recent equity snapshot."""
        if self.storage_type != "sqlite":
            return None
        try:
            conn = self._get_connection()
            row = conn.execute(
                "SELECT config_id FROM equity_snapshots ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self._last_error = None
            return row[0] if row and row[0] else None
        except Exception as e:
            self._last_error = e
            return None

    def get_equity_snapshots(self, config_id: Optional[str] = None,
                             limit: int = 500) -> List[Dict[str, Any]]:
        """Return equity snapshots oldest-first for charting."""
        if self.storage_type != "sqlite":
            return []
        limit = max(1, min(int(limit), 5000))
        try:
            conn = self._get_connection()
            if config_id:
                rows = conn.execute(
                    """
                    SELECT timestamp, total_equity, available_balance, unrealized_pnl,
                           position_value, initial_equity
                    FROM equity_snapshots
                    WHERE config_id = ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ?
                    """,
                    (config_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT timestamp, total_equity, available_balance, unrealized_pnl,
                           position_value, initial_equity
                    FROM equity_snapshots
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to load equity snapshots: {e}")
            return []

        snapshots = [
            {
                "timestamp": row[0],
                "total_equity": float(row[1] or 0),
                "available_balance": float(row[2] or 0),
                "unrealized_pnl": float(row[3] or 0),
                "position_value": float(row[4] or 0),
                "initial_equity": float(row[5]) if row[5] is not None else None,
            }
            for row in reversed(rows)
        ]
        return snapshots

    def save_position_snapshots(self, config_id: Optional[str],
                                positions: List[Dict[str, Any]]) -> None:
        """Replace the latest position snapshot set for ``config_id``."""
        if self.storage_type != "sqlite":
            return
        try:
            conn = self._get_connection()
            now = datetime.now().isoformat()
            conn.execute("DELETE FROM position_snapshots WHERE config_id IS ?", (config_id,))
            for p in positions or []:
                conn.execute(
                    """
                    INSERT INTO position_snapshots
                        (config_id, symbol, side, size, entry_price, mark_price,
                         unrealized_pnl, leverage, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        config_id,
                        str(p.get("symbol") or ""),
                        p.get("side"),
                        float(p.get("size") or 0),
                        float(p.get("entry_price") or 0),
                        float(p.get("mark_price") or 0),
                        float(p.get("unrealized_pnl") or 0),
                        int(p.get("leverage") or 1),
                        now,
                    ),
                )
            conn.commit()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to save position snapshots: {e}")

    def get_position_snapshots(self, config_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Load the latest persisted positions (optionally for one config)."""
        if self.storage_type != "sqlite":
            return []
        try:
            conn = self._get_connection()
            if config_id:
                rows = conn.execute(
                    """
                    SELECT symbol, side, size, entry_price, mark_price,
                           unrealized_pnl, leverage, updated_at
                    FROM position_snapshots
                    WHERE config_id = ? AND size > 0
                    ORDER BY symbol ASC
                    """,
                    (config_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT symbol, side, size, entry_price, mark_price,
                           unrealized_pnl, leverage, updated_at
                    FROM position_snapshots
                    WHERE size > 0
                    ORDER BY updated_at DESC, symbol ASC
                    """
                ).fetchall()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to load position snapshots: {e}")
            return []

        return [
            {
                "symbol": row[0] or "",
                "side": row[1],
                "size": float(row[2] or 0),
                "entry_price": float(row[3] or 0),
                "mark_price": float(row[4] or 0),
                "unrealized_pnl": float(row[5] or 0),
                "leverage": int(row[6] or 1),
                "updated_at": row[7],
            }
            for row in rows
        ]

    def update_trade_pnl(self, order_id: str, pnl: Optional[float],
                         pnl_pct: Optional[float] = None) -> None:
        """Attach realized PnL to an already persisted trade row."""
        if self.storage_type != "sqlite" or not order_id:
            return
        try:
            conn = self._get_connection()
            conn.execute(
                "UPDATE trades SET pnl = ?, pnl_pct = ? WHERE order_id = ?",
                (pnl, pnl_pct, order_id),
            )
            conn.commit()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to update trade pnl for {order_id}: {e}")

    def get_trade_statistics(self, config_id: Optional[str] = None) -> Dict[str, Any]:
        """Aggregate realized PnL and win-rate stats from persisted trades."""
        if self.storage_type != "sqlite":
            return {"total_trades": 0, "closed_trades": 0, "wins": 0,
                    "losses": 0, "realized_pnl": 0.0, "win_rate": 0.0}
        try:
            conn = self._get_connection()
            where = "WHERE config_id = ?" if config_id else ""
            params = (config_id,) if config_id else ()
            row = conn.execute(
                f"""
                SELECT COUNT(*),
                       SUM(CASE WHEN pnl IS NOT NULL THEN 1 ELSE 0 END),
                       SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END),
                       SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END),
                       COALESCE(SUM(pnl), 0)
                FROM trades
                {where}
                """,
                params,
            ).fetchone()
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to compute trade statistics: {e}")
            return {"total_trades": 0, "closed_trades": 0, "wins": 0,
                    "losses": 0, "realized_pnl": 0.0, "win_rate": 0.0}

        total = int(row[0] or 0)
        closed = int(row[1] or 0)
        wins = int(row[2] or 0)
        losses = int(row[3] or 0)
        realized = float(row[4] or 0)
        return {
            "total_trades": total,
            "closed_trades": closed,
            "wins": wins,
            "losses": losses,
            "realized_pnl": realized,
            "win_rate": (wins / closed * 100) if closed > 0 else 0.0,
        }

    def __del__(self):
        self.flush_pending()
        self._close_connection()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.flush_pending()
        self._close_connection()
        return False

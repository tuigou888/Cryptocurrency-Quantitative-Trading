"""Persistence layer for candles, trades and dashboard snapshots.

MySQL is the default backend. SQLite stays available for tests and offline
use, and CSV remains a lightweight candle store. SQL is written once with
``?`` placeholders; the MySQL backend adapts them to ``%s`` at execution time
so every query keeps a single source of truth.
"""

import csv
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

try:
    import pymysql
except ImportError:  # pragma: no cover - optional until MySQL is used
    pymysql = None

from exchange.base import OHLCV
from config.settings import settings
from config import DATA_DIR
from utils.logger import logger
from data.validator import DataValidator

DATABASE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")

MYSQL_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS ohlcv (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        exchange VARCHAR(32) NOT NULL,
        symbol VARCHAR(64) NOT NULL,
        timeframe VARCHAR(16) NOT NULL,
        timestamp VARCHAR(32) NOT NULL,
        open DOUBLE,
        high DOUBLE,
        low DOUBLE,
        close DOUBLE,
        volume DOUBLE,
        PRIMARY KEY (id),
        UNIQUE KEY uq_ohlcv (exchange, symbol, timeframe, timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS tickers (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        exchange VARCHAR(32) NOT NULL,
        symbol VARCHAR(64) NOT NULL,
        timestamp VARCHAR(32) NOT NULL,
        last DOUBLE,
        bid DOUBLE,
        ask DOUBLE,
        high DOUBLE,
        low DOUBLE,
        volume DOUBLE,
        PRIMARY KEY (id),
        KEY idx_tickers_lookup (exchange, symbol, timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS trades (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        exchange VARCHAR(32) NOT NULL,
        symbol VARCHAR(64) NOT NULL,
        order_id VARCHAR(128),
        side VARCHAR(16),
        price DOUBLE,
        amount DOUBLE,
        cost DOUBLE,
        timestamp VARCHAR(32),
        strategy TEXT,
        contracts DOUBLE,
        status VARCHAR(24) NOT NULL DEFAULT 'unknown',
        config_id VARCHAR(128),
        pnl DOUBLE,
        pnl_pct DOUBLE,
        fee DOUBLE,
        mode VARCHAR(16),
        PRIMARY KEY (id),
        KEY idx_trades_lookup (exchange, symbol, timestamp),
        KEY idx_trades_config (config_id, timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS equity_snapshots (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        config_id VARCHAR(128),
        timestamp VARCHAR(32) NOT NULL,
        total_equity DOUBLE,
        available_balance DOUBLE,
        unrealized_pnl DOUBLE,
        position_value DOUBLE,
        initial_equity DOUBLE,
        PRIMARY KEY (id),
        KEY idx_equity_config_ts (config_id, timestamp)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS position_snapshots (
        id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
        config_id VARCHAR(128),
        symbol VARCHAR(64) NOT NULL,
        side VARCHAR(16),
        size DOUBLE,
        entry_price DOUBLE,
        mark_price DOUBLE,
        unrealized_pnl DOUBLE,
        leverage INT DEFAULT 1,
        order_id VARCHAR(128),
        opened_at VARCHAR(32),
        updated_at VARCHAR(32),
        PRIMARY KEY (id),
        KEY idx_positions_config (config_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
)

TRADE_COLUMN_MIGRATIONS = {
    "contracts": "DOUBLE NULL",
    "status": "VARCHAR(24) NOT NULL DEFAULT 'unknown'",
    "config_id": "VARCHAR(128) NULL",
    "pnl": "DOUBLE NULL",
    "pnl_pct": "DOUBLE NULL",
    "fee": "DOUBLE NULL",
    "mode": "VARCHAR(16) NULL",
}

POSITION_COLUMN_MIGRATIONS = {
    "order_id": "VARCHAR(128) NULL",
    "opened_at": "VARCHAR(32) NULL",
}


class StorageError(Exception):
    """Raised when a storage operation fails critically."""

    def __init__(self, message: str, original_error: Optional[Exception] = None):
        self.original_error = original_error
        super().__init__(message)


class DataStorage:
    SUPPORTED_TYPES = ("mysql", "sqlite", "csv")

    def __init__(self, storage_type: str = None, sqlite_path: str = None,
                 csv_path: str = None, mysql_config: Optional[Dict[str, Any]] = None):
        data_config = settings.data or {}
        requested_type = storage_type or data_config.get("storage_type") or "mysql"
        self.storage_type = str(requested_type).strip().lower()
        if not self.storage_type:
            self.storage_type = "mysql"
        if self.storage_type not in self.SUPPORTED_TYPES:
            raise StorageError(
                f"Unsupported storage_type '{self.storage_type}', "
                f"expected one of {', '.join(self.SUPPORTED_TYPES)}"
            )

        self.sqlite_path = sqlite_path or data_config.get("sqlite_path", "data/trading.db")
        self.csv_path = csv_path or data_config.get("csv_path", "data/csv")
        if not Path(self.csv_path).is_absolute():
            self.csv_path = str(DATA_DIR.parent / self.csv_path)
        Path(self.csv_path).mkdir(parents=True, exist_ok=True)

        self.mysql_config = self._build_mysql_config(data_config, mysql_config)

        self._connection = None
        self._local = threading.local()
        self._batch_size = 1000
        self._pending_candles: List[OHLCV] = []
        self._pending_meta: Dict[str, str] = {}
        self._last_error: Optional[Exception] = None

        if self.storage_type == "sqlite":
            if not Path(self.sqlite_path).is_absolute():
                self.sqlite_path = str(DATA_DIR.parent / self.sqlite_path)
            Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            self._init_sqlite()
        elif self.storage_type == "mysql":
            self._init_mysql()

    # ------------------------------------------------------------------
    # Configuration and connections
    # ------------------------------------------------------------------

    @staticmethod
    def _build_mysql_config(data_config: Dict[str, Any],
                            overrides: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        configured = dict(data_config.get("mysql") or {})
        configured.update(overrides or {})

        def resolve(key: str, env_key: str, default: Any) -> Any:
            value = configured.get(key)
            if value in (None, ""):
                value = os.environ.get(env_key, "")
            if value in (None, ""):
                value = default
            return value

        database = str(resolve("database", "MYSQL_DATABASE", "cryptoquant")).strip()
        if not DATABASE_NAME_PATTERN.match(database):
            raise StorageError(
                f"Invalid MySQL database name '{database}': "
                "only letters, digits and underscores are allowed"
            )
        return {
            "host": str(resolve("host", "MYSQL_HOST", "127.0.0.1")),
            "port": int(resolve("port", "MYSQL_PORT", 3306)),
            "user": str(resolve("user", "MYSQL_USER", "root")),
            "password": str(resolve("password", "MYSQL_PASSWORD", "")),
            "database": database,
            "charset": str(resolve("charset", "MYSQL_CHARSET", "utf8mb4")),
            "connect_timeout": int(resolve("connect_timeout", "MYSQL_CONNECT_TIMEOUT", 5)),
        }

    @property
    def uses_database(self) -> bool:
        """True when the backend stores rows in a relational database."""
        return self.storage_type in ("mysql", "sqlite")

    def _get_connection(self):
        if self.storage_type == "mysql":
            return self._get_mysql_connection()
        return self._get_sqlite_connection()

    def _get_sqlite_connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "connection", None)
        if conn is None:
            conn = sqlite3.connect(self.sqlite_path)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            self._local.connection = conn
        return conn

    def _get_mysql_connection(self):
        if pymysql is None:  # pragma: no cover - dependency guard
            raise StorageError("PyMySQL is not installed; run: pip install PyMySQL")

        conn = getattr(self._local, "connection", None)
        if conn is not None:
            try:
                conn.ping()
                return conn
            except Exception as e:
                logger.warning(f"MySQL connection lost, reconnecting: {e}")
                self._reset_connection()

        cfg = self.mysql_config
        conn = pymysql.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            database=cfg["database"],
            charset=cfg["charset"],
            connect_timeout=cfg["connect_timeout"],
            autocommit=False,
        )
        self._local.connection = conn
        return conn

    def _reset_connection(self) -> None:
        conn = getattr(self._local, "connection", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        self._local.connection = None

    def _close_connection(self):
        self._reset_connection()
        if self._connection:
            try:
                self._connection.close()
            except Exception:
                pass
            self._connection = None

    # ------------------------------------------------------------------
    # SQL helpers shared by both database backends
    # ------------------------------------------------------------------

    def _adapt_sql(self, sql: str) -> str:
        if self.storage_type == "mysql":
            return sql.replace("?", "%s")
        return sql

    def _execute(self, sql: str, params: tuple = ()):
        conn = self._get_connection()
        adapted = self._adapt_sql(sql)
        if self.storage_type == "mysql":
            cursor = conn.cursor()
            cursor.execute(adapted, params or None)
            return cursor
        return conn.execute(adapted, params)

    def _executemany(self, sql: str, rows: list) -> None:
        conn = self._get_connection()
        adapted = self._adapt_sql(sql)
        if self.storage_type == "mysql":
            with conn.cursor() as cursor:
                cursor.executemany(adapted, rows)
            return
        conn.executemany(adapted, rows)

    def _fetchall(self, sql: str, params: tuple = ()) -> list:
        cursor = self._execute(sql, params)
        rows = cursor.fetchall()
        if self.storage_type == "mysql":
            cursor.close()
        return rows

    def _fetchone(self, sql: str, params: tuple = ()):
        cursor = self._execute(sql, params)
        row = cursor.fetchone()
        if self.storage_type == "mysql":
            cursor.close()
        return row

    def _commit(self) -> None:
        self._get_connection().commit()

    def _rollback(self) -> None:
        try:
            self._get_connection().rollback()
        except Exception:
            pass

    @staticmethod
    def _is_transient(error: Exception) -> bool:
        message = str(error).lower()
        if "locked" in message or "deadlock" in message or "lock wait timeout" in message:
            return True
        if pymysql is not None and isinstance(error, pymysql.err.InterfaceError):
            return True
        if pymysql is not None and isinstance(error, pymysql.err.OperationalError):
            code = error.args[0] if error.args else None
            # Only connection-level failures (server gone away, lost connection,
            # timeout, too many connections) are worth retrying, not auth errors.
            return code in (2003, 2006, 2013, 1040, 1205, 1213)
        if isinstance(error, sqlite3.OperationalError):
            return True
        return False

    def _run(self, description: str, operation, max_retries: int = 3):
        """Execute *operation* with retries for transient backend failures."""
        last_error: Optional[Exception] = None
        for attempt in range(max_retries):
            try:
                return operation()
            except StorageError:
                raise
            except Exception as e:
                last_error = e
                if attempt < max_retries - 1 and self._is_transient(e):
                    logger.warning(
                        f"{description} attempt {attempt + 1}/{max_retries} failed: {e}, "
                        "retrying"
                    )
                    self._rollback()
                    self._reset_connection()
                    time.sleep(0.1 * (attempt + 1))
                    continue
                break
        self._last_error = last_error
        logger.error(f"{description} failed: {last_error}")
        raise StorageError(f"{description}: {last_error}", original_error=last_error)

    # ------------------------------------------------------------------
    # Schema creation / migration
    # ------------------------------------------------------------------

    def _init_sqlite(self):
        conn = self._get_sqlite_connection()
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
                status TEXT DEFAULT 'unknown',
                config_id TEXT,
                pnl REAL,
                pnl_pct REAL,
                fee REAL,
                mode TEXT
            )
        """)
        trade_columns = {row[1] for row in c.execute("PRAGMA table_info(trades)")}
        for column, definition in TRADE_COLUMN_MIGRATIONS.items():
            if column not in trade_columns:
                c.execute(f"ALTER TABLE trades ADD COLUMN {column} {definition}")
        c.execute(
            "UPDATE trades SET mode = 'dry_run', status = 'simulated' "
            "WHERE order_id LIKE 'DRY_%' "
            "AND (status IS NULL OR status IN ('filled', 'unknown'))"
        )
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
                order_id TEXT,
                opened_at TEXT,
                updated_at TEXT
            )
        """)
        position_columns = {row[1] for row in c.execute("PRAGMA table_info(position_snapshots)")}
        for column, definition in POSITION_COLUMN_MIGRATIONS.items():
            if column not in position_columns:
                c.execute(
                    f"ALTER TABLE position_snapshots ADD COLUMN {column} TEXT NULL"
                )
        c.execute("CREATE INDEX IF NOT EXISTS idx_ohlcv_lookup ON ohlcv(exchange, symbol, timeframe, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_tickers_lookup ON tickers(exchange, symbol, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_trades_lookup ON trades(exchange, symbol, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_equity_config_ts ON equity_snapshots(config_id, timestamp)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_positions_config ON position_snapshots(config_id)")
        conn.commit()

    def _init_mysql(self):
        self._ensure_mysql_database()
        self._run(
            "Create MySQL schema",
            lambda: self._create_mysql_schema(),
        )
        self._run(
            "Migrate MySQL trades table",
            lambda: self._migrate_mysql_trades(),
        )
        self._run(
            "Migrate MySQL position_snapshots table",
            lambda: self._migrate_mysql_position_snapshots(),
        )

    def _ensure_mysql_database(self) -> None:
        """Create the target database when the account is allowed to."""
        cfg = self.mysql_config
        if pymysql is None:  # pragma: no cover - dependency guard
            raise StorageError("PyMySQL is not installed; run: pip install PyMySQL")

        try:
            server = pymysql.connect(
                host=cfg["host"],
                port=cfg["port"],
                user=cfg["user"],
                password=cfg["password"],
                charset=cfg["charset"],
                connect_timeout=cfg["connect_timeout"],
                autocommit=True,
            )
        except Exception as e:
            raise StorageError(
                f"无法连接 MySQL {cfg['user']}@{cfg['host']}:{cfg['port']}: {e}",
                original_error=e,
            )

        try:
            with server.cursor() as cursor:
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{cfg['database']}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
        except Exception as e:
            # Missing CREATE privilege is fine as long as the DB already exists.
            logger.warning(
                f"Could not create MySQL database '{cfg['database']}': {e}"
            )
        finally:
            server.close()

    def _create_mysql_schema(self) -> None:
        for statement in MYSQL_SCHEMA:
            self._execute(statement)
        self._commit()

    def _mysql_trade_columns(self) -> set:
        rows = self._fetchall(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = 'trades'",
            (self.mysql_config["database"],),
        )
        return {row[0] for row in rows}

    def _migrate_mysql_trades(self) -> None:
        existing = self._mysql_trade_columns()
        for column, definition in TRADE_COLUMN_MIGRATIONS.items():
            if column not in existing:
                self._execute(f"ALTER TABLE trades ADD COLUMN {column} {definition}")
        self._execute(
            "UPDATE trades SET mode = 'dry_run', status = 'simulated' "
            "WHERE order_id LIKE 'DRY_%' "
            "AND (status IS NULL OR status IN ('filled', 'unknown'))"
        )
        self._commit()

    def _migrate_mysql_position_snapshots(self) -> None:
        rows = self._fetchall(
            "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = 'position_snapshots'",
            (self.mysql_config["database"],),
        )
        existing = {row[0] for row in rows}
        for column, definition in POSITION_COLUMN_MIGRATIONS.items():
            if column not in existing:
                self._execute(
                    f"ALTER TABLE position_snapshots ADD COLUMN {column} {definition}"
                )
        self._commit()

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def is_healthy(self) -> bool:
        """Check that the configured backend is reachable."""
        try:
            if self.uses_database:
                self._fetchone("SELECT 1")
            else:
                Path(self.csv_path).mkdir(parents=True, exist_ok=True)
            self._last_error = None
            return True
        except Exception as e:
            self._last_error = e
            logger.warning(f"DataStorage health check failed: {e}")
            return False

    def describe(self) -> str:
        """Human-readable backend description used by health checks."""
        if self.storage_type == "mysql":
            cfg = self.mysql_config
            return f"mysql {cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']}"
        if self.storage_type == "sqlite":
            return f"sqlite {Path(self.sqlite_path).name}"
        return f"csv {self.csv_path}"

    # ------------------------------------------------------------------
    # OHLCV
    # ------------------------------------------------------------------

    def save_ohlcv(self, candles: list[OHLCV], exchange: str, symbol: str, timeframe: str) -> None:
        if not candles:
            return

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

        if self.uses_database:
            self._pending_meta = {"exchange": exchange, "symbol": symbol, "timeframe": timeframe}
            self._pending_candles.extend(candles)
            if len(self._pending_candles) >= self._batch_size:
                self.flush_pending()
        else:
            self._save_ohlcv_csv(candles, exchange, symbol, timeframe)

    def flush_pending(self) -> None:
        if self._pending_candles and self._pending_meta:
            self._do_save_ohlcv_db(
                self._pending_candles,
                self._pending_meta["exchange"],
                self._pending_meta["symbol"],
                self._pending_meta["timeframe"],
            )
            self._pending_candles = []

    def _ohlcv_upsert_sql(self) -> str:
        columns = "(exchange, symbol, timeframe, timestamp, open, high, low, close, volume)"
        if self.storage_type == "mysql":
            return (
                f"INSERT INTO ohlcv {columns} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON DUPLICATE KEY UPDATE open = VALUES(open), high = VALUES(high), "
                "low = VALUES(low), close = VALUES(close), volume = VALUES(volume)"
            )
        return f"INSERT OR REPLACE INTO ohlcv {columns} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"

    def _do_save_ohlcv_db(self, candles: list[OHLCV], exchange: str,
                          symbol: str, timeframe: str) -> None:
        rows = [
            (
                exchange, symbol, timeframe,
                candle.timestamp.isoformat(),
                candle.open, candle.high, candle.low, candle.close, candle.volume,
            )
            for candle in candles
        ]

        def operation():
            self._executemany(self._ohlcv_upsert_sql(), rows)
            self._commit()
            logger.debug(
                f"Saved {len(candles)} candles to {self.storage_type} "
                f"for {exchange}/{symbol}/{timeframe}"
            )

        self._run(f"Save OHLCV for {symbol}", operation)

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
        if self.uses_database:
            return self._load_ohlcv_db(exchange, symbol, timeframe, start, end)
        return self._load_ohlcv_csv(exchange, symbol, timeframe, start, end)

    def _load_ohlcv_db(self, exchange: str, symbol: str, timeframe: str,
                       start: Optional[datetime], end: Optional[datetime]) -> pd.DataFrame:
        empty = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        query = (
            "SELECT timestamp, open, high, low, close, volume FROM ohlcv "
            "WHERE exchange = ? AND symbol = ? AND timeframe = ?"
        )
        params: List[Any] = [exchange, symbol, timeframe]
        if start:
            query += " AND timestamp >= ?"
            params.append(start.isoformat())
        if end:
            query += " AND timestamp <= ?"
            params.append(end.isoformat())
        query += " ORDER BY timestamp ASC"

        try:
            rows = self._fetchall(query, tuple(params))
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.error(f"Error loading OHLCV from {self.storage_type} for {symbol}: {e}")
            return empty

        if not rows:
            return empty
        df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df.set_index("timestamp", inplace=True)
        return df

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

    # ------------------------------------------------------------------
    # Trades
    # ------------------------------------------------------------------

    def save_trade(self, exchange: str, symbol: str, order_id: str, side: str,
                   price: float, amount: float, cost: float, strategy: str = "",
                   contracts: Optional[float] = None, status: str = "filled",
                   config_id: Optional[str] = None,
                   pnl: Optional[float] = None, pnl_pct: Optional[float] = None,
                   mode: Optional[str] = None, fee: Optional[float] = None) -> None:
        if not self.uses_database:
            return

        values = (
            exchange, symbol, order_id, side, price, amount, cost,
            datetime.now().isoformat(), strategy, contracts, status, config_id,
            pnl, pnl_pct, mode, fee,
        )

        def operation():
            self._execute("""
                INSERT INTO trades
                    (exchange, symbol, order_id, side, price, amount, cost, timestamp,
                     strategy, contracts, status, config_id, pnl, pnl_pct, mode, fee)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            self._commit()

        self._run(f"Save trade for {symbol}", operation)

    def get_trade_history(self, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        """Return persisted order/trade records, newest first."""
        if not self.uses_database:
            return {"trades": [], "total": 0}

        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        try:
            total = int(self._fetchone("SELECT COUNT(*) FROM trades")[0] or 0)
            rows = self._fetchall(
                """
                SELECT id, exchange, symbol, order_id, side, price, amount, cost,
                       timestamp, strategy, contracts, status, config_id, pnl, pnl_pct, mode, fee
                FROM trades
                ORDER BY timestamp DESC, id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            )
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.error(f"Error loading trade history: {e}")
            return {"trades": [], "total": 0}

        trades = []
        for row in rows:
            (
                row_id, exchange, symbol, order_id, side, price, amount, cost,
                timestamp, strategy, contracts, status, config_id, pnl, pnl_pct, mode, fee,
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
                "fee": float(fee) if fee is not None else None,
                "status": status or "unknown",
                "reason": strategy or "",
                "config_id": config_id,
                "pnl": float(pnl) if pnl is not None else None,
                "pnl_pct": float(pnl_pct) if pnl_pct is not None else None,
                "mode": mode,
            })
        return {"trades": trades, "total": total}

    def update_trade_pnl(self, order_id: str, pnl: Optional[float],
                         pnl_pct: Optional[float] = None,
                         fee: Optional[float] = None) -> None:
        """Attach realized PnL to an already persisted trade row."""
        if not self.uses_database or not order_id:
            return

        def operation():
            if fee is None:
                self._execute(
                    "UPDATE trades SET pnl = ?, pnl_pct = ? WHERE order_id = ?",
                    (pnl, pnl_pct, order_id),
                )
            else:
                self._execute(
                    "UPDATE trades SET pnl = ?, pnl_pct = ?, fee = ? WHERE order_id = ?",
                    (pnl, pnl_pct, fee, order_id),
                )
            self._commit()

        try:
            self._run(f"Update trade pnl for {order_id}", operation)
        except StorageError:
            # Attaching PnL must never break live trading; _run already logged.
            pass

    def update_trade_status(self, order_id: str, status: Optional[str] = None,
                            price: Optional[float] = None,
                            amount: Optional[float] = None,
                            cost: Optional[float] = None,
                            fee: Optional[float] = None) -> None:
        """Update an order row as its lifecycle advances (open -> filled/canceled)."""
        if not self.uses_database or not order_id:
            return
        fields = []
        values: list = []
        for column, value in (
            ("status", status), ("price", price), ("amount", amount),
            ("cost", cost), ("fee", fee),
        ):
            if value is not None:
                fields.append(f"{column} = ?")
                values.append(value)
        if not fields:
            return
        values.append(order_id)

        def operation():
            self._execute(
                f"UPDATE trades SET {', '.join(fields)} WHERE order_id = ?",
                tuple(values),
            )
            self._commit()

        try:
            self._run(f"Update trade status for {order_id}", operation)
        except StorageError:
            # Status sync must never break live trading; _run already logged.
            pass

    def get_trade_statistics(self, config_id: Optional[str] = None) -> Dict[str, Any]:
        """Aggregate realized PnL and win-rate stats from persisted trades."""
        empty = {"total_trades": 0, "closed_trades": 0, "wins": 0,
                 "losses": 0, "realized_pnl": 0.0, "win_rate": 0.0}
        if not self.uses_database:
            return empty
        try:
            where = "WHERE config_id = ?" if config_id else ""
            params = (config_id,) if config_id else ()
            row = self._fetchone(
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
            )
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to compute trade statistics: {e}")
            return empty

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

    # ------------------------------------------------------------------
    # Equity / position snapshots for the dashboard
    # ------------------------------------------------------------------

    def save_equity_snapshot(self, config_id: Optional[str], total_equity: float,
                             available_balance: float = 0.0, unrealized_pnl: float = 0.0,
                             position_value: float = 0.0,
                             initial_equity: Optional[float] = None) -> None:
        """Persist an account equity snapshot used by the home dashboard."""
        if not self.uses_database:
            return

        def operation():
            self._execute(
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
            self._commit()

        try:
            self._run("Save equity snapshot", operation)
        except StorageError:
            pass

    def get_latest_equity_config_id(self) -> Optional[str]:
        """Return the config_id of the most recent equity snapshot."""
        if not self.uses_database:
            return None
        try:
            row = self._fetchone(
                "SELECT config_id FROM equity_snapshots ORDER BY id DESC LIMIT 1"
            )
            self._last_error = None
            return row[0] if row and row[0] else None
        except Exception as e:
            self._last_error = e
            return None

    def get_equity_snapshots(self, config_id: Optional[str] = None,
                             limit: int = 500) -> List[Dict[str, Any]]:
        """Return equity snapshots oldest-first for charting."""
        if not self.uses_database:
            return []
        limit = max(1, min(int(limit), 5000))
        columns = (
            "timestamp, total_equity, available_balance, unrealized_pnl, "
            "position_value, initial_equity"
        )
        try:
            if config_id:
                rows = self._fetchall(
                    f"""
                    SELECT {columns}
                    FROM equity_snapshots
                    WHERE config_id = ?
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ?
                    """,
                    (config_id, limit),
                )
            else:
                rows = self._fetchall(
                    f"""
                    SELECT {columns}
                    FROM equity_snapshots
                    ORDER BY timestamp DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                )
            self._last_error = None
        except Exception as e:
            self._last_error = e
            logger.warning(f"Failed to load equity snapshots: {e}")
            return []

        return [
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

    def save_position_snapshots(self, config_id: Optional[str],
                                positions: List[Dict[str, Any]]) -> None:
        """Replace the latest position snapshot set for ``config_id``."""
        if not self.uses_database:
            return

        delete_sql = (
            "DELETE FROM position_snapshots WHERE config_id = ?"
            if config_id is not None
            else "DELETE FROM position_snapshots WHERE config_id IS NULL"
        )
        delete_params = (config_id,) if config_id is not None else ()
        rows = [
            (
                config_id,
                str(p.get("symbol") or ""),
                p.get("side"),
                float(p.get("size") or 0),
                float(p.get("entry_price") or 0),
                float(p.get("mark_price") or 0),
                float(p.get("unrealized_pnl") or 0),
                int(p.get("leverage") or 1),
                p.get("order_id"),
                p.get("opened_at"),
                datetime.now().isoformat(),
            )
            for p in (positions or [])
        ]

        def operation():
            self._execute(delete_sql, delete_params)
            if rows:
                self._executemany(
                    """
                    INSERT INTO position_snapshots
                        (config_id, symbol, side, size, entry_price, mark_price,
                         unrealized_pnl, leverage, order_id, opened_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )
            self._commit()

        try:
            self._run("Save position snapshots", operation)
        except StorageError:
            pass

    def get_position_snapshots(self, config_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Load the latest persisted positions (optionally for one config)."""
        if not self.uses_database:
            return []
        columns = (
            "symbol, side, size, entry_price, mark_price, "
            "unrealized_pnl, leverage, order_id, opened_at, updated_at"
        )
        try:
            if config_id:
                rows = self._fetchall(
                    f"""
                    SELECT {columns}
                    FROM position_snapshots
                    WHERE config_id = ? AND size > 0
                    ORDER BY symbol ASC
                    """,
                    (config_id,),
                )
            else:
                rows = self._fetchall(
                    f"""
                    SELECT {columns}
                    FROM position_snapshots
                    WHERE size > 0
                    ORDER BY updated_at DESC, symbol ASC
                    """
                )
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
                "order_id": row[7],
                "opened_at": row[8],
                "updated_at": row[9],
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def __del__(self):
        try:
            self.flush_pending()
        except Exception:
            pass
        try:
            self._close_connection()
        except Exception:
            # __init__ may have failed before the connection state existed.
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.flush_pending()
        self._close_connection()
        return False
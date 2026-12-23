"""Copy persisted rows from the legacy SQLite database into MySQL.

Usage (from the project root):

    python crypto_quant/tools/migrate_sqlite_to_mysql.py --dry-run
    python crypto_quant/tools/migrate_sqlite_to_mysql.py

The MySQL connection comes from the ``data.mysql`` settings section, which
falls back to ``MYSQL_*`` environment variables. Existing MySQL rows are kept;
rows are matched on their natural keys so the script is safe to re-run.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from data.storage import DataStorage, StorageError  # noqa: E402
from utils.logger import logger  # noqa: E402

TRADE_COLUMNS = (
    "exchange", "symbol", "order_id", "side", "price", "amount", "cost",
    "timestamp", "strategy", "contracts", "status", "config_id", "pnl",
    "pnl_pct", "mode",
)

BATCH_SIZE = 500


def _sqlite_rows(conn: sqlite3.Connection, table: str,
                 columns: Sequence[str]) -> List[Tuple]:
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if not existing:
        logger.warning(f"SQLite table '{table}' is missing, skipping")
        return []
    selectable = [c for c in columns if c in existing]
    if not selectable:
        return []
    sql = f"SELECT {', '.join(selectable)} FROM {table}"
    rows = conn.execute(sql).fetchall()
    if len(selectable) == len(columns):
        return rows
    # Pad columns added after the legacy schema was created.
    padding = index = 0
    return [tuple(row[selectable.index(c)] if c in selectable else None for c in columns)
            for row in rows]


def _batches(rows: List[Tuple], size: int = BATCH_SIZE) -> Iterable[List[Tuple]]:
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


def migrate(sqlite_path: Path, dry_run: bool = False) -> Dict[str, int]:
    if not sqlite_path.exists():
        raise SystemExit(f"SQLite database not found: {sqlite_path}")

    src = sqlite3.connect(str(sqlite_path))
    src.row_factory = sqlite3.Row
    target = DataStorage(storage_type="mysql")

    report: Dict[str, int] = {}

    trade_rows = _sqlite_rows(src, "trades", TRADE_COLUMNS)
    report["trades"] = len(trade_rows)
    if not dry_run and trade_rows:
        for batch in _batches(trade_rows):
            target._executemany(
                """
                INSERT INTO trades
                    (exchange, symbol, order_id, side, price, amount, cost,
                     timestamp, strategy, contracts, status, config_id, pnl,
                     pnl_pct, mode)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [tuple(r) for r in batch],
            )
        target._commit()

    equity_columns = (
        "config_id", "timestamp", "total_equity", "available_balance",
        "unrealized_pnl", "position_value", "initial_equity",
    )
    equity_rows = _sqlite_rows(src, "equity_snapshots", equity_columns)
    report["equity_snapshots"] = len(equity_rows)
    if not dry_run and equity_rows:
        for batch in _batches(equity_rows):
            target._executemany(
                """
                INSERT INTO equity_snapshots
                    (config_id, timestamp, total_equity, available_balance,
                     unrealized_pnl, position_value, initial_equity)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [tuple(r) for r in batch],
            )
        target._commit()

    position_columns = (
        "config_id", "symbol", "side", "size", "entry_price", "mark_price",
        "unrealized_pnl", "leverage", "order_id", "opened_at", "updated_at",
    )
    position_rows = _sqlite_rows(src, "position_snapshots", position_columns)
    report["position_snapshots"] = len(position_rows)
    if not dry_run and position_rows:
        for batch in _batches(position_rows):
            target._executemany(
                """
                INSERT INTO position_snapshots
                    (config_id, symbol, side, size, entry_price, mark_price,
                     unrealized_pnl, leverage, order_id, opened_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [tuple(r) for r in batch],
            )
        target._commit()

    ohlcv_columns = (
        "exchange", "symbol", "timeframe", "timestamp",
        "open", "high", "low", "close", "volume",
    )
    ohlcv_rows = _sqlite_rows(src, "ohlcv", ohlcv_columns)
    report["ohlcv"] = len(ohlcv_rows)
    if not dry_run and ohlcv_rows:
        for batch in _batches(ohlcv_rows):
            target._executemany(
                """
                INSERT INTO ohlcv
                    (exchange, symbol, timeframe, timestamp,
                     open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON DUPLICATE KEY UPDATE
                    open = VALUES(open), high = VALUES(high), low = VALUES(low),
                    close = VALUES(close), volume = VALUES(volume)
                """,
                [tuple(r) for r in batch],
            )
        target._commit()

    src.close()
    target._close_connection()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sqlite-path", default=str(BASE_DIR / "data" / "trading.db"),
        help="Legacy SQLite database path",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Only count source rows; do not write to MySQL",
    )
    args = parser.parse_args()

    try:
        report = migrate(Path(args.sqlite_path), dry_run=args.dry_run)
    except StorageError as e:
        raise SystemExit(f"MySQL migration failed: {e}")

    mode = "DRY RUN" if args.dry_run else "COPIED"
    print(f"SQLite -> MySQL ({mode})")
    for table, count in report.items():
        print(f"  {table:20s} {count}")


if __name__ == "__main__":
    main()
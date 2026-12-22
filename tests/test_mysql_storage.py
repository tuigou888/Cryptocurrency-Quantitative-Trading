"""Integration tests for the MySQL storage backend.

These tests are skipped unless a MySQL server is reachable with the credentials
from ``crypto_quant/.env`` / ``MYSQL_*`` environment variables. They use a
dedicated ``<database>_test`` schema so they never touch production rows.
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "crypto_quant"))

pymysql = pytest.importorskip("pymysql")

from data.storage import DataStorage  # noqa: E402
from exchange.base import OHLCV  # noqa: E402


def _mysql_settings():
    from config.settings import settings

    cfg = dict((settings.data or {}).get("mysql") or {})
    resolved = {
        "host": cfg.get("host") or os.environ.get("MYSQL_HOST", "127.0.0.1"),
        "port": int(cfg.get("port") or os.environ.get("MYSQL_PORT", 3306)),
        "user": cfg.get("user") or os.environ.get("MYSQL_USER", "root"),
        "password": cfg.get("password") or os.environ.get("MYSQL_PASSWORD", ""),
    }
    return resolved


def _connect(conn_cfg, database=None):
    return pymysql.connect(
        host=conn_cfg["host"], port=conn_cfg["port"], user=conn_cfg["user"],
        password=conn_cfg["password"], database=database,
        charset="utf8mb4", connect_timeout=3, autocommit=True,
    )


@pytest.fixture(scope="module")
def mysql_server():
    cfg = _mysql_settings()
    try:
        conn = _connect(cfg)
    except Exception as e:
        pytest.skip(f"MySQL not reachable: {e}")
    conn.close()
    return cfg


@pytest.fixture()
def mysql_storage(tmp_path, mysql_server):
    cfg = dict(mysql_server)
    cfg["database"] = f"cryptoquant_test_{uuid.uuid4().hex[:8]}"
    storage = DataStorage(
        storage_type="mysql", mysql_config=cfg, csv_path=str(tmp_path / "csv"),
    )
    try:
        yield storage
    finally:
        try:
            conn = storage._get_connection()
            with conn.cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS `{cfg['database']}`")
        except Exception:
            pass
        storage._close_connection()


def test_mysql_schema_created(mysql_storage):
    rows = mysql_storage._fetchall("SHOW TABLES")
    tables = {row[0] for row in rows}
    assert {"ohlcv", "tickers", "trades", "equity_snapshots", "position_snapshots"} <= tables
    assert mysql_storage.is_healthy()
    assert mysql_storage.describe().startswith("mysql ")


def test_mysql_ohlcv_upsert_and_load(mysql_storage):
    from datetime import datetime

    candles = [
        OHLCV(timestamp=datetime(2026, 1, 1, 0, 0), open=1.0, high=2.0, low=0.5, close=1.5, volume=10.0),
        OHLCV(timestamp=datetime(2026, 1, 1, 1, 0), open=1.5, high=2.5, low=1.0, close=2.0, volume=20.0),
    ]
    mysql_storage.save_ohlcv(candles, "binance", "BTC/USDT", "1h")
    mysql_storage.flush_pending()
    df = mysql_storage.load_ohlcv("binance", "BTC/USDT", "1h")
    assert len(df) == 2
    assert df["close"].iloc[-1] == pytest.approx(2.0)

    # Re-saving the same timestamps must update instead of duplicating.
    candles[0].close = 1.75
    mysql_storage.save_ohlcv(candles, "binance", "BTC/USDT", "1h")
    mysql_storage.flush_pending()
    df = mysql_storage.load_ohlcv("binance", "BTC/USDT", "1h")
    assert len(df) == 2
    assert df["close"].iloc[0] == pytest.approx(1.75)


def test_mysql_trade_history_and_pnl(mysql_storage):
    mysql_storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-1", "buy",
        price=45000.0, amount=0.01, cost=450.0, strategy="Golden cross",
        contracts=1.0, status="filled", config_id="demo", mode="sandbox",
    )
    mysql_storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-2", "sell",
        price=45500.0, amount=0.01, cost=455.0, strategy="Death cross",
        contracts=1.0, status="filled", config_id="demo", mode="sandbox",
    )
    mysql_storage.update_trade_pnl("order-2", 5.0, 1.11)

    history = mysql_storage.get_trade_history(limit=10)
    assert history["total"] == 2
    by_id = {t["id"]: t for t in history["trades"]}
    assert by_id["order-2"]["pnl"] == pytest.approx(5.0)
    assert by_id["order-2"]["mode"] == "sandbox"
    assert by_id["order-1"]["pnl"] is None

    stats = mysql_storage.get_trade_statistics(config_id="demo")
    assert stats["total_trades"] == 2
    assert stats["closed_trades"] == 1
    assert stats["win_rate"] == pytest.approx(100.0)


def test_mysql_dry_run_trades_are_simulated(mysql_storage):
    mysql_storage.save_trade(
        "binance", "BTC/USDT", "DRY_LEGACY", "sell",
        price=90.0, amount=0.02, cost=1.8, strategy="Stop loss triggered",
    )
    # Fresh DataStorage instance re-runs the migration on the same schema.
    storage = DataStorage(storage_type="mysql", mysql_config=mysql_storage.mysql_config)
    try:
        trade = storage.get_trade_history(limit=1)["trades"][0]
        assert trade["status"] == "simulated"
        assert trade["mode"] == "dry_run"
    finally:
        storage._close_connection()


def test_mysql_snapshots_and_latest_config(mysql_storage):
    mysql_storage.save_equity_snapshot(
        "demo", 10050.0, 9000.0, 50.0, 1000.0, 10000.0,
    )
    mysql_storage.save_equity_snapshot(
        "demo", 10100.0, 9100.0, 100.0, 1000.0, 10000.0,
    )
    snapshots = mysql_storage.get_equity_snapshots("demo")
    assert [s["total_equity"] for s in snapshots] == [10050.0, 10100.0]
    assert mysql_storage.get_latest_equity_config_id() == "demo"

    mysql_storage.save_position_snapshots("demo", [{
        "symbol": "BTC/USDT:USDT", "side": "long", "size": 0.01,
        "entry_price": 45000.0, "mark_price": 45500.0,
        "unrealized_pnl": 5.0, "leverage": 2,
    }])
    positions = mysql_storage.get_position_snapshots("demo")
    assert positions[0]["size"] == pytest.approx(0.01)
    assert positions[0]["leverage"] == 2

    mysql_storage.save_position_snapshots("demo", [])
    assert mysql_storage.get_position_snapshots("demo") == []


def test_rejects_unsafe_database_name(tmp_path):
    with pytest.raises(Exception):
        DataStorage(
            storage_type="mysql",
            mysql_config={"database": "bad; DROP DATABASE mysql"},
            csv_path=str(tmp_path / "csv"),
        )
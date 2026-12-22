import pytest

from dashboard import trading_control
from dashboard.app import app
from dashboard.routes import dashboard as dashboard_routes
from data.storage import DataStorage
from exchange import config_manager


@pytest.fixture
def storage(tmp_path):
    return DataStorage(
        storage_type="sqlite",
        sqlite_path=str(tmp_path / "summary.db"),
        csv_path=str(tmp_path / "csv"),
    )


def _fake_live_status(**overrides):
    base = {
        "running": False,
        "dry_run": False,
        "sandbox": True,
        "config_id": None,
        "config_name": None,
        "exchange": None,
        "symbol": None,
        "timeframe": None,
        "strategy_id": None,
        "strategy": None,
        "risk": None,
        "account": None,
        "position": {
            "side": None, "size": 0.0, "entry_price": 0.0,
            "mark_price": 0.0, "unrealized_pnl": 0.0, "position_value": 0.0,
        },
        "last_price": None,
        "last_signal": None,
        "last_tick_at": None,
        "open_orders": 0,
        "trade_history_count": 0,
        "trades": [],
        "started_at": None,
        "error": None,
    }
    base.update(overrides)
    return base


@pytest.fixture
def client(tmp_path, monkeypatch, storage):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "temporary")
    monkeypatch.setenv("JWT_SECRET", "temporary")
    monkeypatch.setenv("ENCRYPTION_KEY", "temporary")
    monkeypatch.setattr(dashboard_routes, "DataStorage", lambda: storage)
    monkeypatch.setattr(trading_control.controller, "status", lambda: _fake_live_status())
    config_manager.save_exchange_config("demo", {
        "id": "demo", "name": "OKX Demo", "exchange_id": "okx",
        "sandbox": True, "market_type": "swap",
        "api_key": "k", "secret": "s", "password": "p",
    })
    test_client = app.test_client()
    login = test_client.post("/api/auth/login", json={"username": "admin", "password": "temporary"})
    test_client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + login.json["token"]
    yield test_client


def test_summary_requires_auth():
    response = app.test_client().get("/api/dashboard/summary")
    assert response.status_code == 401


def test_storage_equity_and_position_snapshots(storage):
    storage.save_equity_snapshot(
        "demo", total_equity=10100.0, available_balance=8000.0,
        unrealized_pnl=100.0, position_value=2100.0, initial_equity=10000.0,
    )
    storage.save_equity_snapshot(
        "demo", total_equity=10200.0, available_balance=8100.0,
        unrealized_pnl=200.0, position_value=2100.0, initial_equity=10000.0,
    )
    snapshots = storage.get_equity_snapshots(config_id="demo")
    assert [s["total_equity"] for s in snapshots] == [10100.0, 10200.0]
    assert storage.get_latest_equity_config_id() == "demo"

    storage.save_position_snapshots("demo", [{
        "symbol": "BTC/USDT:USDT", "side": "long", "size": 0.01,
        "entry_price": 45000.0, "mark_price": 45500.0,
        "unrealized_pnl": 5.0, "leverage": 2,
    }])
    positions = storage.get_position_snapshots(config_id="demo")
    assert positions[0]["symbol"] == "BTC/USDT:USDT"
    assert positions[0]["size"] == pytest.approx(0.01)
    assert positions[0]["leverage"] == 2

    # Replacing with an empty list clears stale positions.
    storage.save_position_snapshots("demo", [])
    assert storage.get_position_snapshots(config_id="demo") == []


def test_storage_trade_pnl_and_statistics(storage):
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-1", "buy",
        price=45000.0, amount=0.01, cost=450.0, strategy="Golden cross",
        contracts=1.0, status="filled", config_id="demo",
    )
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-2", "sell",
        price=45500.0, amount=0.01, cost=455.0, strategy="Death cross",
        contracts=1.0, status="filled", config_id="demo",
    )
    storage.update_trade_pnl("order-2", 5.0, 1.11)

    history = storage.get_trade_history(limit=10)
    by_id = {t["id"]: t for t in history["trades"]}
    assert by_id["order-2"]["pnl"] == pytest.approx(5.0)
    assert by_id["order-2"]["pnl_pct"] == pytest.approx(1.11)
    assert by_id["order-1"]["pnl"] is None

    stats = storage.get_trade_statistics(config_id="demo")
    assert stats["total_trades"] == 2
    assert stats["closed_trades"] == 1
    assert stats["wins"] == 1
    assert stats["realized_pnl"] == pytest.approx(5.0)
    assert stats["win_rate"] == pytest.approx(100.0)


def test_summary_returns_persisted_data_after_engine_stops(client, storage):
    storage.save_equity_snapshot(
        "demo", total_equity=10000.0, available_balance=10000.0,
        unrealized_pnl=0.0, position_value=0.0, initial_equity=10000.0,
    )
    storage.save_equity_snapshot(
        "demo", total_equity=10250.0, available_balance=9000.0,
        unrealized_pnl=250.0, position_value=2500.0, initial_equity=10000.0,
    )
    storage.save_position_snapshots("demo", [{
        "symbol": "BTC/USDT:USDT", "side": "long", "size": 0.05,
        "entry_price": 48000.0, "mark_price": 50000.0,
        "unrealized_pnl": 100.0, "leverage": 1,
    }])
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-1", "buy",
        price=48000.0, amount=0.05, cost=2400.0, strategy="Golden cross",
        config_id="demo",
    )

    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["has_data"] is True
    assert data["running"] is False
    assert data["config_id"] == "demo"
    assert data["config_name"] == "OKX Demo"
    assert data["account"]["total_equity"] == pytest.approx(10250.0)
    assert data["account"]["initial_equity"] == pytest.approx(10000.0)
    assert data["account"]["total_return_pct"] == pytest.approx(2.5)
    assert data["account"]["unrealized_pnl"] == pytest.approx(100.0)
    assert data["account"]["position_value"] == pytest.approx(2500.0)
    assert data["account"]["position_ratio"] == pytest.approx(2500.0 / 10250.0 * 100, abs=0.01)
    assert len(data["positions"]) == 1
    position = data["positions"][0]
    assert position["symbol"] == "BTC/USDT:USDT"
    assert position["position_value"] == pytest.approx(2500.0)
    assert position["unrealized_pnl_pct"] == pytest.approx(100.0 / 2400.0 * 100, abs=0.01)
    assert data["metrics"]["total_trades"] == 1
    assert data["equity_curve"]["chart_type"] == "equity_curve"
    assert len(data["equity_curve"]["series"][0]["data"]) == 2
    assert data["drawdown"]["chart_type"] == "drawdown"
    assert len(data["trades"]) == 1


def test_summary_prefers_running_engine_position(client, storage, monkeypatch):
    live = _fake_live_status(
        running=True,
        config_id="demo",
        config_name="OKX Demo",
        exchange="okx",
        symbol="BTC/USDT:USDT",
        timeframe="5m",
        strategy_id="ma_cross",
        strategy={"name": "MA_Cross", "params": {"fast_period": 10, "slow_period": 30}},
        dry_run=False,
        account={
            "total_equity": 10500.0,
            "available_balance": 9000.0,
            "initial_equity": 10000.0,
            "unrealized_pnl": 120.0,
            "position_value": 1500.0,
        },
        position={
            "side": "long", "size": 0.03, "entry_price": 50000.0,
            "mark_price": 51000.0, "unrealized_pnl": 30.0,
            "position_value": 1530.0, "leverage": 1,
        },
        open_orders=1,
        last_price=51000.0,
        last_signal="hold",
        last_tick_at="2026-12-22T10:00:00",
    )
    monkeypatch.setattr(trading_control.controller, "status", lambda: live)
    storage.save_position_snapshots("demo", [{
        "symbol": "ETH/USDT:USDT", "side": "short", "size": 1.0,
        "entry_price": 3000.0, "mark_price": 2900.0,
        "unrealized_pnl": 100.0, "leverage": 1,
    }])

    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["running"] is True
    assert data["account"]["total_equity"] == pytest.approx(10500.0)
    assert data["positions"][0]["symbol"] == "BTC/USDT:USDT"
    assert data["positions"][0]["allocation_pct"] == pytest.approx(1530.0 / 10500.0 * 100, abs=0.01)
    assert data["last_price"] == pytest.approx(51000.0)
    assert data["last_signal"] == "hold"
    assert data["account"]["open_orders"] == 1


def test_summary_without_any_data_returns_empty_state(client):
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["has_data"] is False
    assert data["positions"] == []
    assert data["equity_curve"] is None
    assert data["drawdown"] is None

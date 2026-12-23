import pytest

from dashboard import trading_control
from dashboard.app import app
from dashboard.routes import dashboard as dashboard_routes
from data.storage import DataStorage
from exchange import config_manager
from portfolio import account_service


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


def _okx_account_snapshot(**overrides):
    base = {
        "fetched_at": "2026-12-22T10:00:00",
        "exchange": "okx",
        "config_id": "demo",
        "feasible": True,
        "total_equity": 10250.0,
        "available_balance": 9000.0,
        "initial_equity": 10000.0,
        "total_pnl": 250.0,
        "total_return_pct": 2.5,
        "unrealized_pnl": 100.0,
        "realized_pnl": 150.0,
        "today_pnl": 25.0,
        "today_return_pct": 0.24,
        "win_rate": 50.0,
        "closed_trades": 2,
        "winning_trades": 1,
        "losing_trades": 1,
        "total_trades": 4,
        "open_orders": 1,
        "positions": [{
            "symbol": "BTC/USDT:USDT",
            "side": "long",
            "size": 0.05,
            "entry_price": 48000.0,
            "mark_price": 50000.0,
            "unrealized_pnl": 100.0,
            "unrealized_pnl_pct": 4.1667,
            "position_value": 2500.0,
            "allocation_pct": 2500.0 / 10250.0 * 100,
            "leverage": 1,
            "order_id": "open-order",
            "opened_at": "2026-12-22T09:30:00",
        }],
        "trades": [{
            "id": "fill-1", "order_id": "open-order",
            "time": "2026-12-22T09:30:00", "side": "buy",
            "symbol": "BTC/USDT:USDT", "exchange": "okx",
            "price": 48000.0, "amount": 0.05, "contracts": 5.0,
            "cost": 2400.0, "fee": -1.2, "status": "filled",
            "reason": "", "config_id": "demo", "mode": "sandbox",
            "pnl": None, "pnl_pct": None,
        }],
        "warnings": [],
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
        "order_id": "ORD-1001", "opened_at": "2026-12-22T09:30:00",
    }])
    positions = storage.get_position_snapshots(config_id="demo")
    assert positions[0]["symbol"] == "BTC/USDT:USDT"
    assert positions[0]["size"] == pytest.approx(0.01)
    assert positions[0]["leverage"] == 2
    assert positions[0]["order_id"] == "ORD-1001"
    assert positions[0]["opened_at"] == "2026-12-22T09:30:00"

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


def test_summary_uses_live_okx_account(client, storage, monkeypatch):
    captured = {}

    def fake_snapshot(cfg, force=False, backfill_orders=None):
        captured["cfg"] = cfg
        captured["backfill_orders"] = backfill_orders
        return _okx_account_snapshot()

    monkeypatch.setattr(account_service, "fetch_account_snapshot", fake_snapshot)
    storage.save_equity_snapshot(
        "demo", total_equity=10100.0, available_balance=8900.0,
        unrealized_pnl=50.0, position_value=1200.0, initial_equity=10000.0,
    )

    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["has_data"] is True
    assert data["running"] is False
    assert data["config_id"] == "demo"
    assert data["config_name"] == "OKX Demo"
    assert data["exchange"] == "okx"
    assert captured["cfg"]["id"] == "demo"
    assert data["account"]["total_equity"] == pytest.approx(10250.0)
    assert data["account"]["available_balance"] == pytest.approx(9000.0)
    assert data["account"]["initial_equity"] == pytest.approx(10000.0)
    assert data["account"]["total_return_pct"] == pytest.approx(2.5)
    assert data["account"]["today_pnl"] == pytest.approx(25.0)
    assert data["account"]["unrealized_pnl"] == pytest.approx(100.0)
    assert data["account"]["position_value"] == pytest.approx(2500.0)
    assert data["account"]["position_ratio"] == pytest.approx(2500.0 / 10250.0 * 100, abs=0.01)
    assert data["account"]["open_orders"] == 1
    assert data["metrics"]["win_rate"] == pytest.approx(50.0)
    assert data["metrics"]["closed_trades"] == 2
    assert data["metrics"]["realized_pnl"] == pytest.approx(150.0)
    assert data["metrics"]["total_trades"] == 4
    assert len(data["positions"]) == 1
    position = data["positions"][0]
    assert position["symbol"] == "BTC/USDT:USDT"
    assert position["position_value"] == pytest.approx(2500.0)
    assert position["unrealized_pnl_pct"] == pytest.approx(100.0 / 2400.0 * 100, abs=0.01)
    assert data["trades"][0]["id"] == "fill-1"
    assert data["equity_curve"]["chart_type"] == "equity_curve"
    assert data["drawdown"]["chart_type"] == "drawdown"


def test_summary_surfaces_okx_snapshot_errors(client, monkeypatch):
    def fail(cfg, force=False, backfill_orders=None):
        raise account_service.AccountSnapshotError("Invalid OK-ACCESS-KEY")

    monkeypatch.setattr(account_service, "fetch_account_snapshot", fail)
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["has_data"] is False
    assert "Invalid OK-ACCESS-KEY" in data["error"]
    assert data["account"]["total_equity"] == 0.0


def test_summary_prefers_running_engine_metadata_and_live_positions(client, storage, monkeypatch):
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
        open_orders=1,
        last_price=51000.0,
        last_signal="hold",
        last_tick_at="2026-12-22T10:00:00",
    )
    monkeypatch.setattr(trading_control.controller, "status", lambda: live)
    live_positions = _okx_account_snapshot()["positions"]
    monkeypatch.setattr(
        account_service, "fetch_account_snapshot",
        lambda cfg, force=False, backfill_orders=None: _okx_account_snapshot(
            total_equity=10500.0, positions=live_positions,
        ),
    )

    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["running"] is True
    assert data["strategy_id"] == "ma_cross"
    assert data["account"]["total_equity"] == pytest.approx(10500.0)
    assert data["positions"][0]["symbol"] == "BTC/USDT:USDT"
    assert data["positions"][0]["allocation_pct"] == pytest.approx(
        2500.0 / 10500.0 * 100, abs=0.01,
    )
    assert data["last_price"] == pytest.approx(51000.0)
    assert data["last_signal"] == "hold"
    assert data["account"]["open_orders"] == 1


def test_summary_backfills_position_metadata_from_trade_history(client, storage, monkeypatch):
    captured = {}

    def fake_snapshot(cfg, force=False, backfill_orders=None):
        captured["backfill_orders"] = backfill_orders
        snapshot = _okx_account_snapshot()
        for pos in snapshot["positions"]:
            if not pos.get("order_id") or not pos.get("opened_at"):
                fallback = (backfill_orders or {}).get(pos["symbol"])
                if fallback:
                    pos["order_id"] = pos.get("order_id") or fallback.get("order_id")
                    pos["opened_at"] = pos.get("opened_at") or fallback.get("opened_at")
        return snapshot

    monkeypatch.setattr(account_service, "fetch_account_snapshot", fake_snapshot)
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "close-order", "sell",
        price=46000.0, amount=0.02, cost=920.0, strategy="Death cross",
        config_id="demo",
    )
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "open-order", "buy",
        price=45000.0, amount=0.02, cost=900.0, strategy="Golden cross",
        config_id="demo",
    )

    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    assert captured["backfill_orders"]["BTC/USDT:USDT"]["order_id"] == "open-order"
    position = response.json["positions"][0]
    assert position["order_id"] == "open-order"


def test_summary_without_any_config_returns_empty_state(client, monkeypatch):
    config_manager.delete_exchange_config("demo")
    response = client.get("/api/dashboard/summary")
    assert response.status_code == 200
    data = response.json
    assert data["has_data"] is False
    assert data["positions"] == []
    assert data["equity_curve"] is None
    assert data["drawdown"] is None

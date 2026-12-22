import threading

import pytest

from dashboard import trading_control
from dashboard.app import app
from exchange import config_manager


class FakeEngine:
    def __init__(self, **kwargs):
        self.exchange_id = kwargs["exchange_id"]
        self.strategy = kwargs["strategy"]
        self.symbol = kwargs["symbol"]
        self.timeframe = kwargs["timeframe"]
        self.dry_run = kwargs["dry_run"]
        self.config_id = kwargs["config_id"]
        self._running = False
        self._stop_event = threading.Event()
        self.started_with_immediate = None
        self.stopped = False
        self.order_manager = self
        self.trade_history = []

    def start(self, run_immediately=False):
        self.started_with_immediate = run_immediately
        self._running = True
        self._stop_event.wait(10)

    def stop(self):
        self.stopped = True
        self._running = False
        self._stop_event.set()

    def get_status(self):
        return {
            "running": self._running,
            "dry_run": self.dry_run,
            "sandbox": True,
            "config_id": self.config_id,
            "exchange": self.exchange_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "strategy": self.strategy.info(),
            "risk": {"daily_pnl": 0.0},
            "position": {"side": "long", "size": 0.001, "entry_price": 45000.0},
            "open_orders": 0,
            "trade_history_count": 0,
        }

    def get_trade_history(self):
        return self.trade_history


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "temporary")
    monkeypatch.setenv("JWT_SECRET", "temporary")
    monkeypatch.setenv("ENCRYPTION_KEY", "temporary")
    monkeypatch.setattr(trading_control, "TradingEngine", FakeEngine)
    controller = trading_control.controller
    with controller._lock:
        controller._reset_locked()
    client = app.test_client()
    login = client.post("/api/auth/login", json={"username": "admin", "password": "temporary"})
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + login.json["token"]
    yield client
    with controller._lock:
        controller._reset_locked()


def test_trading_routes_require_auth():
    client = app.test_client()
    assert client.get("/api/trading/status").status_code == 401
    assert client.get("/api/trading/history").status_code == 401
    assert client.post("/api/trading/start", json={}).status_code == 401
    assert client.post("/api/trading/stop", json={}).status_code == 401


def test_start_rejects_non_sandbox_config(client):
    config_manager.save_exchange_config("live", {
        "id": "live", "name": "live", "exchange_id": "okx",
        "sandbox": False, "market_type": "swap",
    })
    response = client.post("/api/trading/start", json={"config_id": "live"})
    assert response.status_code == 403
    assert "沙盒" in response.json["error"]


def test_start_validation_errors(client):
    config_manager.save_exchange_config("demo", {
        "id": "demo", "name": "demo", "exchange_id": "okx",
        "sandbox": True, "market_type": "swap",
    })
    assert client.post("/api/trading/start", json={}).status_code == 400
    assert client.post("/api/trading/start", json={"config_id": "missing"}).status_code == 404
    assert client.post("/api/trading/start", json={
        "config_id": "demo", "strategy": "no_such",
    }).status_code == 400
    assert client.post("/api/trading/start", json={
        "config_id": "demo", "timeframe": "7m",
    }).status_code == 400
    assert client.post("/api/trading/start", json={
        "config_id": "demo", "strategy": "ma_cross", "params": {"fast_period": "bad"},
    }).status_code == 400


def test_start_status_stop_lifecycle(client):
    config_manager.save_exchange_config("demo", {
        "id": "demo", "name": "OKX Demo", "exchange_id": "okx",
        "sandbox": True, "market_type": "swap",
        "api_key": "k", "secret": "s", "password": "p",
    })

    response = client.post("/api/trading/start", json={
        "config_id": "demo",
        "strategy": "ma_cross",
        "symbol": "BTC/USDT",
        "timeframe": "5m",
        "dry_run": False,
        "params": {"fast_period": 5, "slow_period": 10},
    })
    assert response.status_code == 200
    data = response.json
    assert data["success"] is True
    assert data["running"] is True
    assert data["config_name"] == "OKX Demo"
    assert data["config_id"] == "demo"
    assert data["strategy_id"] == "ma_cross"
    assert data["position"]["side"] == "long"
    assert data["trades"] == []

    status = client.get("/api/trading/status").json
    assert status["running"] is True
    assert status["exchange"] == "okx"

    # Only one engine may run at a time.
    second = client.post("/api/trading/start", json={"config_id": "demo"})
    assert second.status_code == 409

    stop = client.post("/api/trading/stop")
    assert stop.status_code == 200
    assert stop.json["success"] is True
    assert stop.json["running"] is False

    status = client.get("/api/trading/status").json
    assert status["running"] is False
    assert status["config_id"] is None


def test_stop_without_running_engine(client):
    response = client.post("/api/trading/stop")
    assert response.status_code == 409


def test_strategies_endpoint_lists_numeric_defaults(client):
    response = client.get("/api/trading/strategies")
    assert response.status_code == 200
    items = {item["id"]: item for item in response.json}
    assert {"ma_cross", "macd", "rsi", "grid"} <= set(items)
    assert items["ma_cross"]["params"]["fast_period"] == 10
    assert items["grid"]["params"]["amount_per_grid"] == 0.001
    assert "center_price" not in items["grid"]["params"]


def test_status_serializes_trade_base_amount_and_contracts(client):
    from exchange.base import Order, OrderSide, OrderStatus, OrderType
    from execution.order_manager import ExecutedTrade
    from risk.manager import RiskCheckResult
    from strategy.base import Signal, SignalType

    config_manager.save_exchange_config("demo", {
        "id": "demo", "name": "OKX Demo", "exchange_id": "okx",
        "sandbox": True, "market_type": "swap",
        "api_key": "k", "secret": "s", "password": "p",
    })
    start = client.post("/api/trading/start", json={
        "config_id": "demo",
        "strategy": "ma_cross",
        "symbol": "BTC/USDT",
        "timeframe": "5m",
    })
    assert start.status_code == 200

    engine = trading_control.controller._engine
    order = Order(
        id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
        order_type=OrderType.MARKET, price=45580.7, amount=1.09,
        status=OrderStatus.FILLED, filled=1.09, cost=496.83,
    )
    signal = Signal(
        signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
        price=45580.7, reason="Golden cross",
    )
    engine.trade_history.append(ExecutedTrade(
        order=order, signal=signal, risk_check=RiskCheckResult(approved=True),
        base_amount=0.0109, contracts=1.09,
    ))

    status = client.get("/api/trading/status").json
    assert status["sandbox"] is True
    trade = status["trades"][0]
    assert trade["amount"] == pytest.approx(0.0109)
    assert trade["contracts"] == pytest.approx(1.09)
    assert trade["cost"] == pytest.approx(496.83)


def test_history_endpoint_returns_persisted_trades(client, tmp_path, monkeypatch):
    from data.storage import DataStorage

    storage = DataStorage(
        storage_type="sqlite",
        sqlite_path=str(tmp_path / "history.db"),
        csv_path=str(tmp_path / "csv"),
    )
    storage.save_trade(
        "okx", "BTC/USDT:USDT", "order-1", "buy",
        price=45580.7, amount=0.0109, cost=496.83,
        strategy="Golden cross", contracts=1.09,
        status="filled", config_id="demo",
    )
    storage.save_trade(
        "binance", "BTC/USDT", "DRY_2", "sell",
        price=90.0, amount=0.02, cost=1.8,
        strategy="Stop loss triggered", status="open",
    )
    monkeypatch.setattr(trading_control.controller, "_storage", storage)

    response = client.get("/api/trading/history?limit=1&offset=0")
    assert response.status_code == 200
    data = response.json
    assert data["total"] == 2
    assert len(data["trades"]) == 1
    newest = data["trades"][0]
    assert newest["id"] == "DRY_2"
    assert newest["status"] == "open"
    assert newest["reason"] == "Stop loss triggered"
    assert newest["exchange"] == "binance"

    page2 = client.get("/api/trading/history?limit=1&offset=1").json
    assert page2["trades"][0]["id"] == "order-1"
    assert page2["trades"][0]["contracts"] == pytest.approx(1.09)
    assert page2["trades"][0]["config_id"] == "demo"

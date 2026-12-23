from unittest.mock import Mock

import pytest

from dashboard.app import app
from exchange import config_manager, factory


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "temporary")
    monkeypatch.setenv("JWT_SECRET", "temporary")
    monkeypatch.setenv("ENCRYPTION_KEY", "temporary")
    client = app.test_client()
    assert client.get("/api/exchanges").status_code == 401
    login = client.post("/api/auth/login", json={"username": "admin", "password": "temporary"})
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + login.json["token"]
    return client


def test_sandbox_config(client):
    cfg = dict(id="demo", exchange_id="okx", sandbox=True, api_key="key", secret="secret")
    assert client.post("/api/exchanges", json=cfg).json["success"]
    assert client.get("/api/exchanges").json[0]["api_key"] != "key"
    assert config_manager.get_exchange_config("demo")["secret"] == "secret"


def test_switch_endpoint(monkeypatch):
    exchange = Mock(options={})
    monkeypatch.setattr(factory.ccxt, "binance", lambda config: exchange)
    factory.create_exchange_instance("binance", sandbox=True)
    exchange.set_sandbox_mode.assert_called_once_with(True)


@pytest.fixture
def exchange(monkeypatch):
    mock = Mock()
    monkeypatch.setattr(config_manager, "create_exchange_instance", lambda **kwargs: mock)
    config_manager.save_exchange_config("demo", dict(sandbox=True, market_type="spot"))
    return mock


@pytest.mark.parametrize("flag", [False, None, "false"])
def test_reject_live(client, exchange, flag):
    config_manager.save_exchange_config("live", dict(sandbox=flag))
    for path in ("order", "orders/cancel"):
        response = client.post("/api/sandbox/" + path, json=dict(config_id="live", amount=1))
        assert response.status_code == 403
    assert not exchange.mock_calls


def test_order(client, exchange):
    exchange.create_order.return_value = {"id": "42", "status": "closed"}
    order = dict(config_id="demo", symbol="ETH/USDT", side="buy", type="market", amount=1)
    for invalid in ({"amount": ""}, {"amount": "nan"}, {"type": "limit"}, {"price": 50}):
        assert client.post("/api/sandbox/order", json=order | invalid).status_code == 400
    exchange.create_order.assert_not_called()
    assert client.post("/api/sandbox/order", json=order).json["order_id"] == "42"
    exchange.create_order.assert_called_once_with("ETH/USDT", "market", "buy", 1, None)
    exchange.fetch_open_orders.return_value = [{"id": "43"}]
    assert client.post("/api/sandbox/orders/cancel", json=order).json["canceled"] == 1
    exchange.cancel_order.assert_called_once_with("43", "ETH/USDT")


def test_binance_swap_demo(monkeypatch):
    exchange = Mock(options={})
    monkeypatch.setattr(factory.ccxt, "binance", lambda config: exchange)
    factory.create_exchange_instance("binance", sandbox=True, market_type=factory.MarketType.SWAP)
    exchange.enable_demo_trading.assert_called_once_with(True)
    exchange.set_sandbox_mode.assert_not_called()


def test_swap_symbol(client, exchange):
    config_manager.save_exchange_config("demo", dict(sandbox=True, market_type="swap"))
    exchange.create_order.return_value = {"id": "43"}
    params = dict(config_id="demo", symbol="ETH/USDT", side="sell", amount=1, type="limit", price=5)
    assert client.post("/api/sandbox/order", json=params).json["success"]
    exchange.create_order.assert_called_once_with("ETH/USDT:USDT", "limit", "sell", 1, 5)


@pytest.mark.parametrize("exchange_id", ["okx", "binance", "bybit"])
@pytest.mark.parametrize("sandbox", [True, False])
def test_only_sandbox_uses_environment_proxy(monkeypatch, exchange_id, sandbox):
    monkeypatch.delenv("EXCHANGE_PROXY", raising=False)
    monkeypatch.delenv("SANDBOX_PROXY", raising=False)
    proxy = "http://127.0.0.1:9876"
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, proxy)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)

    exchange = factory.create_exchange_instance(exchange_id, sandbox=sandbox)
    try:
        settings = exchange.session.merge_environment_settings(
            "https://example.org/markets", {}, None, None, None
        )
        assert settings["proxies"].get("https") == (proxy if sandbox else None)
    finally:
        exchange.close()


@pytest.mark.parametrize("exchange_id", ["okx", "binance", "bybit"])
@pytest.mark.parametrize("sandbox", [True, False])
def test_sandbox_proxy_without_shell_proxy(monkeypatch, exchange_id, sandbox):
    monkeypatch.delenv("EXCHANGE_PROXY", raising=False)
    for name in ("HTTPS_PROXY", "ALL_PROXY", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    proxy = "http://127.0.0.1:9876"
    monkeypatch.setenv("SANDBOX_PROXY", proxy)
    exchange = factory.create_exchange_instance(exchange_id, sandbox=sandbox)
    try:
        _, https_proxy, _ = exchange.check_proxy_settings("https://example.org")
        assert https_proxy == (proxy if sandbox else None)
    finally:
        exchange.close()


def test_update_preserves_blank_credentials(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    monkeypatch.setenv("ENCRYPTION_KEY", "temporary")
    cfg = dict(id="okx-demo", exchange_id="okx", name="okx", sandbox=True,
               market_type="swap", api_key="key-1", secret="secret-1", password="pass-1")
    assert client.post("/api/exchanges", json=cfg).json["success"]

    # Update non-secret fields and send masked/blank credentials back.
    listed = client.get("/api/exchanges").json[0]
    payload = dict(listed, name="okx-renamed", api_key=listed["api_key"],
                   secret="", password="")
    assert client.put("/api/exchanges/okx-demo", json=payload).json["success"]

    stored = config_manager.get_exchange_config("okx-demo")
    assert stored["name"] == "okx-renamed"
    assert stored["api_key"] == "key-1"
    assert stored["secret"] == "secret-1"
    assert stored["password"] == "pass-1"

    # New credentials replace the old ones.
    payload = dict(payload, api_key="key-2", secret="secret-2", password="pass-2")
    assert client.put("/api/exchanges/okx-demo", json=payload).json["success"]
    stored = config_manager.get_exchange_config("okx-demo")
    assert stored["api_key"] == "key-2"
    assert stored["secret"] == "secret-2"
    assert stored["password"] == "pass-2"


def test_update_missing_config_returns_404(client, tmp_path, monkeypatch):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    response = client.put("/api/exchanges/missing", json={"name": "x"})
    assert response.status_code == 404


def _clear_cached_exchanges():
    with config_manager._EXCHANGE_CACHE_LOCK:
        cached = list(config_manager._CACHED_EXCHANGES.values())
        config_manager._CACHED_EXCHANGES.clear()
        config_manager._CACHED_EXCHANGE_FAILURES.clear()
    for ex, *_ in cached:
        try:
            ex.close()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def clear_exchange_cache():
    _clear_cached_exchanges()
    yield
    _clear_cached_exchanges()


def test_sandbox_routes_reuse_cached_exchange(client, exchange):
    config_manager.save_exchange_config("demo", dict(sandbox=True, market_type="swap"))
    exchange.fetch_balance.return_value = {}
    exchange.fetch_positions.return_value = []
    exchange.fetch_open_orders.return_value = []

    assert client.get("/api/sandbox/balance?config_id=demo").status_code == 200
    assert client.get("/api/sandbox/balance?config_id=demo").status_code == 200
    assert client.get("/api/sandbox/positions?config_id=demo").status_code == 200
    assert client.get("/api/sandbox/orders?config_id=demo&symbol=BTC/USDT").status_code == 200

    # One client per config: markets are loaded once and the shared client is not closed.
    assert exchange.load_markets.call_count == 1
    assert exchange.close.call_count == 0
    assert exchange.fetch_balance.call_count == 2


def test_sandbox_exchange_failure_is_cached_briefly(client, monkeypatch):
    config_manager.save_exchange_config("demo", dict(sandbox=True, market_type="swap"))
    calls = []

    def fail(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("network down")

    monkeypatch.setattr(config_manager, "create_exchange_instance", fail)
    assert client.get("/api/sandbox/balance?config_id=demo").status_code == 422
    assert client.get("/api/sandbox/positions?config_id=demo").status_code == 422
    assert client.get("/api/sandbox/orders?config_id=demo&symbol=BTC/USDT").status_code == 422
    # Only the first request pays for the failed connection attempt.
    assert len(calls) == 1

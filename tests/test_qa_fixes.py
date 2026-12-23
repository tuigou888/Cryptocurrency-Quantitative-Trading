"""Regression tests for the third-round QA defect fixes."""

import json
from unittest.mock import Mock

import pytest

from dashboard import common, trading_control
from dashboard.app import app
from exchange import config_manager


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "temporary")
    monkeypatch.setenv("JWT_SECRET", "temporary")
    monkeypatch.setenv("ENCRYPTION_KEY", "temporary")
    config_manager._CONNECTION_STATUS.clear()
    client = app.test_client()
    login = client.post("/api/auth/login", json={"username": "admin", "password": "temporary"})
    assert login.status_code == 200
    client.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + login.json["token"]
    yield client
    config_manager._CONNECTION_STATUS.clear()


def _save_cfg(**overrides):
    cfg = dict(
        id="okx-demo", name="okx", exchange_id="okx", sandbox=True,
        market_type="swap", api_key="key-1234", secret="secret-1234", password="pass-1234",
    )
    cfg.update(overrides)
    config_manager.save_exchange_config(cfg["id"], cfg)
    return cfg


# ---------------------------------------------------------------------------
# D-01 / exchange credential masking
# ---------------------------------------------------------------------------

def test_get_single_exchange_masks_all_credentials(client):
    _save_cfg()
    response = client.get("/api/exchanges/okx-demo")
    assert response.status_code == 200
    body = response.json
    assert body["api_key"] == "****"
    assert body["secret"] == "****"
    assert body["password"] == "****"
    assert body["has_api_key"] is True
    assert body["has_secret"] is True
    assert body["has_password"] is True
    raw = json.dumps(body)
    assert "key-1234" not in raw and "secret-1234" not in raw and "pass-1234" not in raw


def test_list_exchange_masks_credentials_consistently(client):
    _save_cfg()
    items = client.get("/api/exchanges").json
    assert items[0]["api_key"] == "****"
    assert items[0]["secret"] == "****"
    assert items[0]["password"] == "****"


# ---------------------------------------------------------------------------
# D-12 / exchange validation and status codes
# ---------------------------------------------------------------------------

def test_exchange_config_id_validation(client):
    bad = client.post("/api/exchanges", json={"id": "../../etc/passwd", "exchange_id": "okx"})
    assert bad.status_code == 400
    ok = client.post("/api/exchanges", json={"id": "okx-demo", "exchange_id": "okx", "sandbox": True})
    assert ok.status_code == 200


def test_put_and_delete_error_shapes(client):
    _save_cfg()
    bad_body = client.put("/api/exchanges/okx-demo", data="not-json", content_type="application/json")
    assert bad_body.status_code == 400
    assert "JSON" in bad_body.json["error"]
    missing = client.delete("/api/exchanges/does-not-exist")
    assert missing.status_code == 404
    assert missing.json["success"] is False


def test_connection_status_exposed(client, monkeypatch):
    _save_cfg()

    def fail(cfg):
        raise RuntimeError("network down")

    monkeypatch.setattr(config_manager, "create_exchange_from_config", fail)
    result = config_manager.test_exchange_connection("okx-demo")
    assert result["success"] is False
    item = client.get("/api/exchanges").json[0]
    assert item["status"] == "disconnected"
    assert item["last_tested_at"]
    assert item["last_message"]


# ---------------------------------------------------------------------------
# D-03 / /api/config
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("section", ["trading", "risk", "backtest", "notification", "data"])
def test_config_post_updates_section(client, section):
    response = client.post("/api/config", json={section: {"__test_marker__": 1}})
    assert response.status_code == 200
    assert response.json["success"] is True
    assert response.json["config"][section]["__test_marker__"] == 1


def test_config_post_rejects_bad_input(client):
    assert client.post("/api/config", json={"badkey": 1}).status_code == 400
    assert client.post("/api/config", json={"risk": {"api_key": "x"}}).status_code == 400
    assert client.post("/api/config", json={"risk": "not-object"}).status_code == 400
    assert client.post("/api/config", data="not-json", content_type="application/json").status_code == 400
    assert client.post("/api/config", json={"risk": {"stop_loss_pct": float("inf")}}).status_code == 400


def test_config_post_merges_nested_section(client):
    before = client.get("/api/config").json["risk"]
    res = client.post("/api/config", json={"risk": {"stop_loss_pct": 0.05}})
    assert res.status_code == 200
    after = res.json["config"]["risk"]
    assert after["stop_loss_pct"] == 0.05
    assert after.get("max_drawdown_pct") == before.get("max_drawdown_pct")


# ---------------------------------------------------------------------------
# D-04 / D-05 / backtest params and errors
# ---------------------------------------------------------------------------

def _fake_market_data(days=60, symbol="BTC/USDT", timeframe="1h"):
    import numpy as np
    import pandas as pd

    np.random.seed(42)
    periods = days * 24
    dates = pd.date_range(end=pd.Timestamp.now(), periods=periods, freq="1h")
    price = 40000
    prices = []
    for _ in range(periods):
        price *= (1 + np.random.normal(0.0001, 0.008))
        prices.append(price)
    return pd.DataFrame({
        "open": prices, "high": [p * 1.005 for p in prices],
        "low": [p * 0.995 for p in prices], "close": prices,
        "volume": [100] * periods,
    }, index=dates)


def test_backtest_rejects_bad_strategy_and_params(client, monkeypatch):
    monkeypatch.setattr(common, "fetch_real_market_data", _fake_market_data)
    cases = [
        {"strategy": "nope"},
        {"params": [1, 2]},
        {"params": {"fast_period": "abc"}},
        {"params": {"foo": 1}},
        {"params": {"fast_period": 50, "slow_period": 10}},
        {"capital": "NaN"},
    ]
    for body in cases:
        response = client.post("/api/backtest", json=body)
        assert response.status_code == 400, body
        assert isinstance(response.json, dict)
        assert "error" in response.json


def test_backtest_accepts_null_params(client, monkeypatch):
    monkeypatch.setattr(common, "fetch_real_market_data", _fake_market_data)
    response = client.post("/api/backtest", json={"days": 5, "params": None})
    assert response.status_code == 200
    assert response.json["metrics"]["initial_capital"] == 10000


def test_backtest_commission_and_slippage_take_effect(client, monkeypatch):
    monkeypatch.setattr(common, "fetch_real_market_data", _fake_market_data)
    low = client.post("/api/backtest", json={
        "strategy": "ma_cross", "days": 20, "capital": 10000,
        "commission": 0, "slippage": 0,
    }).json["metrics"]
    high = client.post("/api/backtest", json={
        "strategy": "ma_cross", "days": 20, "capital": 10000,
        "commission": 0.05, "slippage": 0.05,
    }).json["metrics"]
    assert low["final_capital"] != high["final_capital"]


# ---------------------------------------------------------------------------
# D-06 / kline timeframe limits
# ---------------------------------------------------------------------------

def test_bars_per_day_timeframes():
    assert common._bars_per_day("1m") == 1440
    assert common._bars_per_day("4h") == 6
    assert common._bars_per_day("1d") == 1


@pytest.mark.parametrize("timeframe,expected", [("1m", 1440), ("5m", 288), ("4h", 6), ("1d", 1)])
def test_kline_limit_follows_timeframe(monkeypatch, timeframe, expected):
    import ccxt

    seen = {"calls": []}
    base_ts = 1700000000000

    def candles(exchange, symbol, tf, since=None, limit=None, **kwargs):
        seen["tf"] = tf
        seen["calls"].append({"since": since, "limit": limit})
        if since is not None:
            return [[since, 11, 13, 10, 12, 99]]
        return [[base_ts + i * 60000, 11, 13, 10, 12, 99] for i in range(limit or 0)]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    common.fetch_real_market_data(1, "BTC/USDT", timeframe)
    assert seen["tf"] == timeframe
    if expected <= 300:
        assert seen["calls"][0]["limit"] == expected
    else:
        # OKX caps a single request at 300 rows; larger requests paginate.
        assert seen["calls"][0]["limit"] == 300
        assert len(seen["calls"]) > 1


# ---------------------------------------------------------------------------
# D-05 / chart endpoints validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "/api/v1/charts/equity_curve?strategy_id=nope&days=5",
    "/api/v1/charts/equity_curve?days=5&capital=abc",
    "/api/v1/charts/equity_curve?days=5&downsample=abc",
    "/api/v1/charts/bundle?strategy_id=nope&days=5",
    "/api/v1/charts/returns?days=5&freq=bogus",
    "/api/live?strategy=nope",
    "/api/risk?days=abc",
    "/api/overview?capital=abc",
    "/api/compare?days=0",
])
def test_invalid_chart_requests_return_json_400(client, path):
    response = client.get(path)
    assert response.status_code == 400, path
    assert response.is_json
    assert "error" in response.json


# ---------------------------------------------------------------------------
# D-07 / health ready
# ---------------------------------------------------------------------------

def test_health_ready_returns_200_even_if_exchange_degraded(monkeypatch):
    fake = Mock()
    fake.health_check.return_value = False
    monkeypatch.setattr("exchange.ccxt_connector.ExchangeFactory.create_public",
                        lambda *args, **kwargs: fake)
    client = app.test_client()
    response = client.get("/health/ready")
    assert response.status_code == 200
    data = response.json
    assert data["status"] == "ready"
    assert data["checks"]["database"]["status"] == "ok"
    assert data["checks"]["exchange"]["status"] == "degraded"


# ---------------------------------------------------------------------------
# D-08 / auto trading input validation
# ---------------------------------------------------------------------------

@pytest.fixture
def trading_client(client, tmp_path, monkeypatch):
    monkeypatch.setattr(trading_control, "TradingEngine", trading_control.TradingEngine)
    _save_cfg()
    controller = trading_control.controller
    with controller._lock:
        controller._reset_locked()
    yield client
    with controller._lock:
        controller._reset_locked()


def test_trading_start_rejects_malformed_symbol(trading_client):
    response = trading_client.post("/api/trading/start", json={
        "config_id": "okx-demo", "symbol": "not a pair",
    })
    assert response.status_code == 400
    assert "交易对" in response.json["error"]


def test_trading_start_rejects_unknown_symbol(trading_client, monkeypatch):
    def reject(cfg, symbol):
        raise trading_control.TradingControlError(f"交易对 '{symbol}' 不存在", 400)

    monkeypatch.setattr(trading_control, "_verify_symbol_exists", reject)
    response = trading_client.post("/api/trading/start", json={
        "config_id": "okx-demo", "symbol": "NOTA/PAIR",
    })
    assert response.status_code == 400
    assert "不存在" in response.json["error"]


def test_trading_start_rejects_invalid_strategy_param_range(trading_client):
    response = trading_client.post("/api/trading/start", json={
        "config_id": "okx-demo", "strategy": "ma_cross",
        "params": {"fast_period": 0, "slow_period": 30},
    })
    assert response.status_code == 400
    assert "fast_period" in response.json["error"]


def test_trading_history_validates_limit_offset(trading_client):
    assert trading_client.get("/api/trading/history?limit=0").status_code == 400
    assert trading_client.get("/api/trading/history?limit=abc").status_code == 400
    assert trading_client.get("/api/trading/history?offset=-1").status_code == 400
    assert trading_client.get("/api/trading/history?limit=10&offset=0").status_code == 200

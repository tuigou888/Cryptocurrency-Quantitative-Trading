import json

import ccxt
import pytest

from config.settings import settings
from dashboard import common
from dashboard.app import app
from dashboard.cache import backtest_cache, chart_cache
from exchange.base import MarketType
from exchange.ccxt_connector import CcxtConnector, ExchangeFactory
from exchange.factory import create_exchange_instance


@pytest.fixture(autouse=True)
def clear_caches():
    for cache in (backtest_cache, chart_cache):
        cache.clear()
    ExchangeFactory.reset()
    yield
    for cache in (backtest_cache, chart_cache):
        cache.clear()
    ExchangeFactory.reset()


def test_public_market_proxy_isolated(monkeypatch):
    proxy = "http://localhost:9999"
    monkeypatch.setenv("MARKET_DATA_PROXY", proxy)
    monkeypatch.delenv("EXCHANGE_PROXY", raising=False)
    monkeypatch.setitem(settings.exchanges["okx"], "api_key", "private")
    seen = []

    def candles(exchange, symbol, timeframe, limit=None, **kwargs):
        seen.append((exchange.httpsProxy, exchange.apiKey, limit))
        return [[1700000000000, 11, 13, 10, 12, 99]]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    frame = common.fetch_real_market_data(7)
    assert seen == [(proxy, "", 168)]
    assert frame.close.tolist() == [12]
    assert create_exchange_instance("okx").httpsProxy is None


def test_exchange_proxy(monkeypatch):
    monkeypatch.setenv("EXCHANGE_PROXY", "http://localhost:9998")
    assert create_exchange_instance("bybit").httpsProxy == "http://localhost:9998"


def test_unavailable_market_does_not_return_sample(monkeypatch):
    def fail(*args, **kwargs):
        raise ccxt.RequestTimeout("upstream")

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", fail)
    response = app.test_client().get("/api/v1/charts/bundle")
    assert response.status_code == 503
    assert "MARKET_DATA_PROXY" in response.json["error"]


@pytest.mark.parametrize("name", ["compare", "risk", "bundle"])
def test_chart_contract(monkeypatch, name):
    def candles(exchange, symbol, timeframe, limit=None, **kwargs):
        return [[1700000000000 + i * 3600000, 11, 13, 10, 12, 99] for i in range(limit or 1)]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    response = app.test_client().get(f"/api/v1/charts/{name}?days=7")
    assert response.status_code == 200
    data = response.json["data"]
    json.dumps(data, allow_nan=False)
    if name == "compare":
        assert data["return_bar"]["series"]
        assert data["compare_list"][0]["profit_factor"] is None
    elif name == "risk":
        chart = data["rolling_sharpe_chart"]
        assert len(chart["series"][0]["data"]) == len(chart["x_axis"]["data"])
        assert chart["series"][0]["data"][0] is None
    else:
        assert data["metrics"]["profit_factor"] is None


def test_legacy_root_redirects_to_vue_frontend(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:3000")
    client = app.test_client()
    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:3000/"
    assert b"/api/assets/plotly.min.js" not in response.data


def test_long_backtest_uses_all_pages_and_caches_bundle(monkeypatch):
    requests = []
    base_ts = 1700000000000

    def candles(exchange, symbol, timeframe, since=None, limit=None, **kwargs):
        requests.append((limit, since))
        start = since if since is not None else base_ts
        return [[start + i * 3600000, 11, 13, 10, 12, 99] for i in range(limit or 0)]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    client = app.test_client()
    for _ in range(2):
        assert client.get("/api/v1/charts/bundle?days=60").status_code == 200
    # 1440 hourly bars require 5 OKX pages (300, 300, 300, 300, 240).
    assert [limit for limit, _ in requests] == [300, 300, 300, 300, 240]
    assert all(since is not None for _, since in requests)


def test_public_connector_is_reused_across_market_fetches(monkeypatch):
    def candles(exchange, symbol, timeframe, limit=None, **kwargs):
        return [[1700000000000, 11, 13, 10, 12, 99]]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    first = ExchangeFactory.create_public("okx")
    second = ExchangeFactory.create_public("okx")
    assert first is second
    assert first.exchange is second.exchange


def test_swap_connector_paginates_okx_ohlcv(monkeypatch):
    connector = CcxtConnector("okx", MarketType.SWAP, public_only=True)
    assert connector._max_ohlcv_limit() == 300

    calls = []
    base_ts = 1700000000000

    def candles(exchange, symbol, timeframe, since=None, limit=None, **kwargs):
        calls.append((since, limit))
        start = since if since is not None else base_ts
        return [[start + i * 3600000, 11, 13, 10, 12, 99] for i in range(limit or 0)]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    rows = connector.get_ohlcv("BTC/USDT:USDT", "1h", limit=720)
    assert len(rows) == 720
    assert [limit for _, limit in calls] == [300, 300, 120]


def test_market_data_is_cached_between_requests(monkeypatch):
    calls = []

    def candles(exchange, symbol, timeframe, limit=None, **kwargs):
        calls.append(limit)
        return [[1700000000000, 11, 13, 10, 12, 99]]

    monkeypatch.setattr(ccxt.okx, "fetch_ohlcv", candles)
    first = common.fetch_real_market_data(7)
    second = common.fetch_real_market_data(7)
    assert calls == [168]
    assert first.close.tolist() == [12]
    assert second.close.tolist() == [12]
    # Callers get a copy so mutating one frame cannot corrupt the cache.
    second["close"] = 0
    assert common.fetch_real_market_data(7).close.tolist() == [12]

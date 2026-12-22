import json

import ccxt
import pytest

from config.settings import settings
from dashboard import common
from dashboard.app import app
from dashboard.cache import backtest_cache, chart_cache
from exchange.ccxt_connector import ExchangeFactory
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
    monkeypatch.setitem(settings.exchanges["binance"], "api_key", "private")
    seen = []

    def candles(exchange, symbol, timeframe, limit, **kwargs):
        seen.append((exchange.httpsProxy, exchange.apiKey, limit))
        return [[1700000000000, 11, 13, 10, 12, 99]]

    monkeypatch.setattr(ccxt.binance, "fetch_ohlcv", candles)
    frame = common.fetch_real_market_data(7)
    assert seen == [(proxy, "", 168)]
    assert frame.close.tolist() == [12]
    assert create_exchange_instance("binance").httpsProxy is None


def test_exchange_proxy(monkeypatch):
    monkeypatch.setenv("EXCHANGE_PROXY", "http://localhost:9998")
    assert create_exchange_instance("bybit").httpsProxy == "http://localhost:9998"


def test_unavailable_market_does_not_return_sample(monkeypatch):
    def fail(*args, **kwargs):
        raise ccxt.RequestTimeout("upstream")

    monkeypatch.setattr(ccxt.binance, "fetch_ohlcv", fail)
    response = app.test_client().get("/api/v1/charts/bundle")
    assert response.status_code == 503
    assert "MARKET_DATA_PROXY" in response.json["error"]


@pytest.mark.parametrize("name", ["compare", "risk", "bundle"])
def test_chart_contract(monkeypatch, name):
    def candles(exchange, symbol, timeframe, limit, **kwargs):
        return [[1700000000000 + i * 3600000, 11, 13, 10, 12, 99] for i in range(limit)]

    monkeypatch.setattr(ccxt.binance, "fetch_ohlcv", candles)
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


def test_plotly_is_served_locally():
    client = app.test_client()
    assert b'/api/assets/plotly.min.js' in client.get('/').data
    response = client.get('/api/assets/plotly.min.js')
    assert response.status_code == 200
    assert b'plotly.js' in response.data[:200]


def test_long_backtest_uses_all_pages_and_caches_bundle(monkeypatch):
    requests = []

    def candles(exchange, symbol, timeframe, limit, params):
        requests.append((limit, params["paginationCalls"]))
        return [[1700000000000 + i * 3600000, 11, 13, 10, 12, 99] for i in range(limit)]

    monkeypatch.setattr(ccxt.binance, "fetch_ohlcv", candles)
    client = app.test_client()
    for _ in range(2):
        assert client.get("/api/v1/charts/bundle?days=60").status_code == 200
    assert requests == [(1440, 2)]

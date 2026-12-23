from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from portfolio import account_service


def _raw_balance():
    return {
        "free": {"USDT": 4468.0, "BTC": 1.0},
        "total": {"USDT": 4959.0, "BTC": 1.0, "OKB": 100.0, "ETH": 1.0},
        "info": {
            "data": [{
                "totalEq": "59075.4",
                "details": [
                    {"ccy": "USDT", "upl": "-9.4"},
                    {"ccy": "BTC", "upl": "0"},
                ],
            }]
        },
    }


def _exchange():
    exchange = Mock()
    exchange.fetch_balance.return_value = _raw_balance()
    exchange.fetch_my_trades.return_value = [
        {
            "id": "4986506524", "order": "order-buy",
            "datetime": "2026-12-21T05:28:11.612Z",
            "symbol": "BTC/USDT:USDT", "side": "buy",
            "price": 45580.7, "amount": 1.08, "cost": 492.27,
            "fee": {"currency": "USDT", "cost": 0.246},
        },
        {
            "id": "4986210795", "order": "order-buy",
            "datetime": "2026-12-22T02:15:13.672Z",
            "symbol": "BTC/USDT:USDT", "side": "sell",
            "price": 46000.0, "amount": 1.1, "cost": 506.0,
            "fee": {"currency": "USDT", "cost": 0.25},
        },
    ]
    exchange.fetch_positions.return_value = [{
        "symbol": "BTC/USDT:USDT", "side": "long",
        "contracts": 2.19, "contractSize": 0.01,
        "entryPrice": 45303.84, "markPrice": 44872.45,
        "unrealizedPnl": -9.45, "percentage": -1.9, "leverage": 2.0,
        "datetime": "2026-12-21T05:28:11.612Z",
        "info": {"tradeId": "4986506524", "posId": "4205090979270586371"},
    }]
    exchange.privateGetAccountBills.return_value = {
        "code": "0",
        "data": [
            {
                "billId": "b1", "ts": "1797905713672", "ccy": "USDT",
                "type": "2", "subType": "1", "balChg": "-0.2476",
                "pnl": "0", "fee": "-0.2476", "tradeId": "4986506524",
                "ordId": "order-buy",
            },
            {
                "billId": "b2", "ts": "1797823880315", "ccy": "USDT",
                "type": "2", "subType": "2", "balChg": "-0.0321",
                "pnl": "-0.0093", "fee": "-0.0228", "tradeId": "4986210795",
                "ordId": "order-buy",
            },
        ],
    }
    exchange.privateGetAccountPositionsHistory.return_value = {
        "code": "0",
        "data": [
            {
                "posId": "p1", "instId": "BTC-USDT-SWAP", "direction": "long",
                "realizedPnl": "-0.048", "pnl": "-0.0026",
                "openAvgPx": "45582.9", "closeAvgPx": "45580.3",
                "closeTotalPos": "0.1", "fee": "-0.045",
            },
            {
                "posId": "p2", "instId": "BTC-USDT-SWAP", "direction": "long",
                "realizedPnl": "0.05", "pnl": "0.08",
                "openAvgPx": "45000", "closeAvgPx": "45100",
                "closeTotalPos": "0.1", "fee": "-0.03",
            },
        ],
    }
    exchange.privateGetTradeFillsHistory.return_value = {
        "code": "0",
        "data": [
            {
                "tradeId": "4986506524", "ordId": "order-buy",
                "instId": "BTC-USDT-SWAP", "side": "buy",
                "fillPx": "45580.7", "fillSz": "1.08", "fee": "-0.246",
                "ts": "1797905713672",
            },
            {
                "tradeId": "4986210795", "ordId": "order-buy",
                "instId": "BTC-USDT-SWAP", "side": "sell",
                "fillPx": "46000.0", "fillSz": "1.1", "fee": "-0.25",
                "ts": "1797823880315",
            },
        ],
    }
    exchange.fetch_open_orders.return_value = [{"id": "open-1"}]
    exchange.market.return_value = {"contract": True, "contractSize": 0.01}
    return exchange


@pytest.fixture(autouse=True)
def clear_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(account_service, "_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(account_service, "_CACHE_FILE", tmp_path / "snapshot_cache.json")
    account_service.clear_account_cache()
    account_service._CONTRACT_SIZE_CACHE.clear()
    account_service._CONTRACT_SIZE_TS.clear()
    yield
    account_service.clear_account_cache()


def test_fetch_account_snapshot_builds_live_okx_summary(monkeypatch):
    exchange = _exchange()
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config", lambda cfg, load_markets=True: exchange,
    )
    cfg = {
        "id": "demo", "exchange_id": "okx", "sandbox": True,
        "market_type": "swap", "updated_at": "v1",
    }

    snapshot = account_service.fetch_account_snapshot(cfg)

    assert snapshot["exchange"] == "okx"
    assert snapshot["total_equity"] == pytest.approx(59075.4)
    assert snapshot["available_balance"] == pytest.approx(4468.0)
    assert snapshot["unrealized_pnl"] == pytest.approx(-9.45)
    # Realized PnL is the sum of realizedPnl from OKX position history.
    assert snapshot["realized_pnl"] == pytest.approx(0.002)
    assert snapshot["closed_trades"] == 2
    assert snapshot["winning_trades"] == 1
    assert snapshot["losing_trades"] == 1
    assert snapshot["win_rate"] == pytest.approx(50.0)
    assert snapshot["open_orders"] == 1

    positions = snapshot["positions"]
    assert len(positions) == 1
    position = positions[0]
    assert position["symbol"] == "BTC/USDT:USDT"
    assert position["size"] == pytest.approx(0.0219)
    assert position["position_value"] == pytest.approx(44872.45 * 0.0219)
    assert position["order_id"] == "order-buy"
    assert position["opened_at"] == "2026-12-21T05:28:11.612Z"

    trades = snapshot["trades"]
    assert [t["id"] for t in trades] == ["4986210795", "4986506524"]
    assert trades[0]["amount"] == pytest.approx(0.011)
    assert trades[0]["contracts"] == pytest.approx(1.1)
    # The fixture's sell fill predates the buy fill, so no entry lot matches;
    # net PnL still deducts this fill's own fee.
    assert trades[0]["fee"] == pytest.approx(0.25)
    assert trades[0]["mode"] == "sandbox"
    assert trades[0]["pnl"] == pytest.approx(-0.0093 - 0.25)
    assert trades[1]["pnl"] == pytest.approx(0.0)
    assert snapshot["fees"] == pytest.approx(0.246 + 0.25)


def test_okx_fee_allocation_matches_entry_fee_fifo(monkeypatch):
    exchange = Mock()
    exchange.publicGetPublicInstruments.return_value = {
        "data": [{"instId": "BTC-USDT-SWAP", "ctVal": "0.01"}],
    }
    fills = [
        {
            "tradeId": "buy-1", "instId": "BTC-USDT-SWAP", "side": "buy",
            "fillPx": "45000", "fillSz": "2", "fee": "-0.9", "ts": "1000",
        },
        {
            "tradeId": "sell-1", "instId": "BTC-USDT-SWAP", "side": "sell",
            "fillPx": "45500", "fillSz": "2", "fee": "-0.91", "ts": "2000",
        },
    ]
    bills = [
        {"tradeId": "buy-1", "pnl": "0", "fee": "-0.9", "subType": "1"},
        {"tradeId": "sell-1", "pnl": "10", "fee": "-0.91", "subType": "2"},
    ]
    details, open_fees = account_service._allocate_okx_trade_fees(
        fills, bills, {}, exchange,
    )
    assert details["buy-1"]["pnl"] == pytest.approx(0.0)
    assert details["sell-1"]["fee"] == pytest.approx(1.81)
    assert details["sell-1"]["pnl"] == pytest.approx(10 - 1.81)
    assert open_fees == pytest.approx(0.0)


def test_fetch_account_snapshot_caches_and_supports_backfill(monkeypatch):
    exchange = _exchange()
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config", lambda cfg, load_markets=True: exchange,
    )
    cfg = {"id": "demo", "exchange_id": "okx", "sandbox": True, "market_type": "swap"}

    first = account_service.fetch_account_snapshot(cfg)
    second = account_service.fetch_account_snapshot(cfg)
    assert second["fetched_at"] == first["fetched_at"]
    assert exchange.fetch_balance.call_count == 1

    backfilled = account_service.fetch_account_snapshot(
        cfg,
        backfill_orders={"BTC/USDT:USDT": {"order_id": "persisted-order", "opened_at": "t0"}},
    )
    # Backfill only fills missing metadata; OKX data wins when present.
    assert backfilled["positions"][0]["order_id"] == "order-buy"


def test_fetch_account_snapshot_falls_back_to_bill_pnl_for_spot(monkeypatch):
    exchange = _exchange()
    exchange.fetch_positions.return_value = []
    exchange.privateGetAccountPositionsHistory.return_value = {"code": "0", "data": []}
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config", lambda cfg, load_markets=True: exchange,
    )
    cfg = {"id": "spot", "exchange_id": "okx", "sandbox": True, "market_type": "spot"}

    snapshot = account_service.fetch_account_snapshot(cfg)

    assert snapshot["closed_trades"] == 1
    # Spot bills: net pnl = gross pnl + fee; opening-leg fees are included.
    assert snapshot["realized_pnl"] == pytest.approx(-0.0093 - 0.0228 - 0.2476)
    assert snapshot["win_rate"] == pytest.approx(0.0)


def test_fetch_account_snapshot_raises_when_balance_unavailable(monkeypatch):
    exchange = _exchange()
    exchange.fetch_balance.side_effect = RuntimeError("Invalid OK-ACCESS-KEY")
    exchange.privateGetAccountBalance.side_effect = RuntimeError("Invalid OK-ACCESS-KEY")
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config",
        lambda cfg, load_markets=True: exchange,
    )
    cfg = {"id": "demo", "exchange_id": "bybit", "sandbox": True, "market_type": "swap"}

    with pytest.raises(account_service.AccountSnapshotError):
        account_service.fetch_account_snapshot(cfg)


def test_account_return_derived_from_okx_pnl(monkeypatch):
    exchange = _exchange()
    exchange.privateGetAccountPositionsHistory.return_value = {
        "code": "0",
        "data": [{"realizedPnl": "100.0"}],
    }
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config", lambda cfg, load_markets=True: exchange,
    )
    cfg = {"id": "demo", "exchange_id": "okx", "sandbox": True, "market_type": "swap"}

    snapshot = account_service.fetch_account_snapshot(cfg)
    expected_total_pnl = snapshot["realized_pnl"] + snapshot["unrealized_pnl"]
    expected_initial = snapshot["total_equity"] - expected_total_pnl
    assert snapshot["initial_equity"] == pytest.approx(expected_initial)
    assert snapshot["total_return_pct"] == pytest.approx(
        expected_total_pnl / expected_initial * 100,
    )


def test_okx_raw_snapshot_uses_private_endpoints_without_load_markets(monkeypatch):
    exchange = Mock()
    exchange.privateGetAccountBalance.return_value = {"data": [{
        "totalEq": "59075.4",
        "details": [{"ccy": "USDT", "availEq": "4468.0", "upl": "-9.4"}],
    }]}
    exchange.privateGetAccountBills.return_value = {"data": [{
        "billId": "b1", "ts": "1797905713672", "ccy": "USDT",
        "balChg": "-0.2", "pnl": "0", "tradeId": "t1",
        "ordId": "o1", "type": "2", "subType": "1",
    }]}
    exchange.privateGetTradeFillsHistory.return_value = {"data": [{
        "tradeId": "t1", "ordId": "o1", "instId": "BTC-USDT-SWAP",
        "side": "buy", "fillPx": "45000", "fillSz": "1.1",
        "fee": "-0.2", "ts": "1797905713672",
    }]}
    exchange.privateGetAccountPositions.return_value = {"data": [{
        "instId": "BTC-USDT-SWAP", "pos": "2.19", "posSide": "net",
        "avgPx": "45303.8", "markPx": "44872.4", "upl": "-9.4",
        "uplRatio": "-0.019", "lever": "2", "cTime": "1797830891612",
        "tradeId": "t1",
    }]}
    exchange.privateGetAccountPositionsHistory.return_value = {"data": [
        {"posId": "p1", "realizedPnl": "-30.0"},
    ]}
    exchange.privateGetTradeOrdersPending.return_value = {"data": []}
    exchange.publicGetPublicInstruments.return_value = {
        "data": [{"instId": "BTC-USDT-SWAP", "ctVal": "0.01"}],
    }

    calls = []
    monkeypatch.setattr(
        account_service, "get_cached_exchange_from_config",
        lambda cfg, load_markets=True: (calls.append(load_markets), exchange)[1],
    )
    cfg = {"id": "demo", "exchange_id": "okx", "sandbox": True, "market_type": "swap"}
    snapshot = account_service.fetch_account_snapshot(cfg)

    assert calls == [False]
    assert snapshot["total_equity"] == pytest.approx(59075.4)
    assert snapshot["available_balance"] == pytest.approx(4468.0)
    assert snapshot["position_count"] if "position_count" in snapshot else len(snapshot["positions"]) == 1
    position = snapshot["positions"][0]
    assert position["symbol"] == "BTC/USDT:USDT"
    assert position["size"] == pytest.approx(0.0219)
    assert position["order_id"] == "o1"
    assert snapshot["trades"][0]["amount"] == pytest.approx(0.011)
    assert snapshot["realized_pnl"] == pytest.approx(-30.0)


def _account_snapshot(equity=10100.0):
    return {
        "fetched_at": datetime.now().isoformat(),
        "exchange": "okx",
        "config_id": "demo",
        "total_equity": equity,
        "available_balance": 5000.0,
        "initial_equity": 10000.0,
        "total_pnl": equity - 10000.0,
        "total_return_pct": (equity - 10000.0) / 10000.0 * 100,
        "unrealized_pnl": 20.0,
        "realized_pnl": 80.0,
        "today_pnl": 10.0,
        "win_rate": 50.0,
        "closed_trades": 2,
        "total_trades": 4,
        "positions": [],
        "trades": [],
    }


def _fake_storage(snapshots):
    class FakeStorage:
        def get_equity_snapshots(self, config_id=None, limit=5000):
            return snapshots

        def get_latest_equity_config_id(self):
            return "demo"

    return FakeStorage()


def test_account_risk_reads_real_account_snapshots(monkeypatch):
    from portfolio import account_analytics

    now = datetime.now()
    snapshots = [
        {
            "timestamp": (now - timedelta(minutes=50 - i * 10)).isoformat(),
            "total_equity": equity,
            "initial_equity": 10000.0,
        }
        for i, equity in enumerate([10000.0, 10050.0, 10020.0, 10080.0, 10050.0])
    ]
    monkeypatch.setattr(
        account_analytics, "resolve_account_config",
        lambda config_id=None: {"id": "demo", "name": "okx", "exchange_id": "okx"},
    )
    monkeypatch.setattr(
        account_analytics, "DataStorage", lambda *a, **k: _fake_storage(snapshots),
    )
    monkeypatch.setattr(
        account_service, "fetch_account_snapshot",
        lambda cfg, **kwargs: _account_snapshot(),
    )

    data = account_analytics.build_account_risk("demo", 365)

    assert data["insufficient_data"] is False
    assert data["source"]["type"] == "account"
    assert data["source"]["exchange"] == "okx"
    assert data["source"]["snapshots"] >= 5
    assert data["summary"]["max_drawdown_pct"] > 0
    assert data["summary"]["period_label"]
    assert len(data["drawdown_chart"]["x_axis"]["data"]) == len(
        data["drawdown_chart"]["series"][0]["data"]
    )
    metrics = {m["metric"]: m["value"] for m in data["risk_metrics"]}
    assert metrics["账户权益 (USDT)"] == "$10,100.00"
    assert metrics["平仓交易数"] == "2"


def test_account_risk_reports_insufficient_snapshots(monkeypatch):
    from portfolio import account_analytics

    monkeypatch.setattr(
        account_analytics, "resolve_account_config",
        lambda config_id=None: {"id": "demo", "name": "okx", "exchange_id": "okx"},
    )
    monkeypatch.setattr(
        account_analytics, "DataStorage", lambda *a, **k: _fake_storage([]),
    )
    monkeypatch.setattr(
        account_service, "fetch_account_snapshot",
        lambda cfg, **kwargs: _account_snapshot(),
    )

    data = account_analytics.build_account_risk("demo", 365)
    assert data["insufficient_data"] is True
    assert data["source"]["type"] == "account"
    assert data["risk_metrics"] == []


def test_account_monthly_groups_real_equity_snapshots(monkeypatch):
    from portfolio import account_analytics

    month1 = (datetime.now() - timedelta(days=45)).replace(
        day=1, hour=10, minute=0, second=0, microsecond=0,
    )
    month2 = (month1 + timedelta(days=35)).replace(day=1, hour=10)
    snapshots = [
        {"timestamp": month1.isoformat(), "total_equity": 10000.0, "initial_equity": 10000.0},
        {"timestamp": (month1 + timedelta(hours=1)).isoformat(), "total_equity": 10200.0, "initial_equity": 10000.0},
        {"timestamp": month2.isoformat(), "total_equity": 10200.0, "initial_equity": 10000.0},
        {"timestamp": (month2 + timedelta(hours=1)).isoformat(), "total_equity": 9996.0, "initial_equity": 10000.0},
    ]
    monkeypatch.setattr(
        account_analytics, "resolve_account_config",
        lambda config_id=None: {"id": "demo", "name": "okx", "exchange_id": "okx"},
    )
    monkeypatch.setattr(
        account_analytics, "DataStorage", lambda *a, **k: _fake_storage(snapshots),
    )
    monkeypatch.setattr(
        account_service, "fetch_account_snapshot",
        lambda cfg, **kwargs: _account_snapshot(9996.0),
    )

    data = account_analytics.build_account_monthly_returns("demo", 365)

    assert data["insufficient_data"] is False
    assert data["source"]["type"] == "account"
    points = data["series"][0]["data"]
    values = sorted(point["value"] for point in points)
    assert values[0] == pytest.approx(-2.0, abs=0.05)
    assert values[-1] == pytest.approx(2.0, abs=0.05)


def test_chart_api_validates_strategy_params_and_protects_account_endpoints():
    from dashboard.app import app

    client = app.test_client()
    assert client.get("/api/v1/charts/bundle?days=5&params=not-json").status_code == 400
    bad_range = client.get(
        '/api/v1/charts/bundle?days=5&params={"fast_period":30,"slow_period":10}',
    )
    assert bad_range.status_code == 400
    assert bad_range.json["field"] == "fast_period"
    assert client.get("/api/v1/charts/account_risk").status_code == 401
    assert client.get("/api/v1/charts/account_monthly").status_code == 401

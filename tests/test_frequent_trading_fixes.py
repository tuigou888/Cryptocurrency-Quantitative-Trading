"""Regression tests for the automated frequent-trading remediation items.

Covers P0-1 .. P0-8 and P1-1 described in
docs/automated-trading-remediation.md.
"""

import threading
import time
from datetime import datetime, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest

import ccxt

from core.engine import TradingEngine
from exchange.base import MarketType, Order, OrderSide, OrderStatus, OrderType
from exchange.ccxt_connector import CcxtConnector
from exchange.errors import OrderPlacementUncertain
from execution.order_manager import OrderManager
from risk.manager import RiskManager
from strategy.base import Signal, SignalType
from strategy.ma_cross import MACrossStrategy


# ---------------------------------------------------------------------------
# P0-1 order idempotency / retry semantics
# ---------------------------------------------------------------------------


class TestOrderIdempotency:
    def _connector(self, exchange):
        connector = object.__new__(CcxtConnector)
        connector.exchange_id = "okx"
        connector.market_type = MarketType.SWAP
        connector._exchange = exchange
        connector._circuit_breaker = Mock()
        return connector

    def test_create_order_does_not_retry_on_timeout_and_reconciles(self):
        exchange = Mock()
        exchange.create_order.side_effect = ccxt.RequestTimeout("timeout")
        existing_raw = {
            "id": "ord-1", "symbol": "BTC/USDT:USDT", "side": "buy",
            "type": "market", "price": 100.0, "amount": 1.0,
            "status": "closed", "filled": 1.0, "cost": 100.0,
            "clientOrderId": "ignored-in-response",
        }
        exchange.fetch_order.return_value = existing_raw

        connector = self._connector(exchange)
        order = connector.create_order(
            "BTC/USDT:USDT", OrderSide.BUY, OrderType.MARKET, 1.0,
        )

        assert exchange.create_order.call_count == 1
        assert order.id == "ord-1"
        assert order.client_order_id.startswith("cq")
        params = exchange.create_order.call_args.kwargs["params"]
        assert params["clientOrderId"] == order.client_order_id
        # Reconciliation queried by client order id.
        assert exchange.fetch_order.call_args.args[0] == order.client_order_id

    def test_create_order_raises_uncertain_when_reconcile_fails(self):
        exchange = Mock()
        exchange.create_order.side_effect = ccxt.RequestTimeout("timeout")
        exchange.fetch_order.side_effect = ccxt.RequestTimeout("still down")

        connector = self._connector(exchange)
        with pytest.raises(OrderPlacementUncertain) as exc:
            connector.create_order(
                "BTC/USDT:USDT", OrderSide.BUY, OrderType.MARKET, 1.0,
            )
        assert exc.value.client_order_id.startswith("cq")
        assert exchange.create_order.call_count == 1

    def test_business_exchange_error_is_not_retried(self):
        exchange = Mock()
        exchange.fetch_order_book.side_effect = ccxt.ExchangeError("bad symbol")
        connector = self._connector(exchange)
        with pytest.raises(ccxt.ExchangeError):
            connector.get_order_book("BTC/USDT:USDT")
        assert exchange.fetch_order_book.call_count == 1

    def test_uncertain_order_is_tracked_for_reconciliation(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01, "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.side_effect = OrderPlacementUncertain(
            "uncertain", client_order_id="cq123",
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.01,
        )
        result = manager.execute_signal(signal, 10000)
        assert not result.success
        assert "uncertain" in result.error.lower()
        assert "cq123" in manager._uncertain_orders


# ---------------------------------------------------------------------------
# P0-2 tracked order fills
# ---------------------------------------------------------------------------


class TestTrackedOrderFills:
    def _manager(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01, "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.OPEN, filled=0.0,
        )
        connector.get_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.OPEN, filled=0.0,
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        return manager, connector

    def test_open_order_is_tracked_and_partial_then_full_fills_are_incremental(self):
        manager, connector = self._manager()
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.02,
        )
        result = manager.execute_signal(signal, 10000)
        assert result.success
        assert result.order.status == OrderStatus.OPEN
        assert result.trade.base_amount == 0.0
        assert "o1" in manager._tracked_orders

        connector.get_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.PARTIALLY_FILLED, filled=1.0,
        )
        updates = manager.refresh_tracked_orders()
        assert len(updates) == 1
        assert updates[0][2] == pytest.approx(0.01)
        assert "o1" in manager._tracked_orders

        connector.get_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.FILLED, filled=2.0,
        )
        updates = manager.refresh_tracked_orders()
        assert len(updates) == 1
        assert updates[0][2] == pytest.approx(0.01)
        assert "o1" not in manager._tracked_orders
        assert "o1" not in manager._open_orders
        # No further updates once terminal.
        assert manager.refresh_tracked_orders() == []

    def test_first_partial_fill_is_accounted_and_full_fill_adds_remainder(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(engine.portfolio_tracker, "get_total_equity", lambda: 10000.0)
        partial = Order(
            id="partial-1", symbol="BTC/USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.PARTIALLY_FILLED, filled=1.0,
        )
        full = Order(
            id="partial-1", symbol="BTC/USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.FILLED, filled=2.0,
        )
        connector = Mock()
        connector.create_order.return_value = partial
        connector.get_order.return_value = partial
        engine.order_manager._connector = connector

        engine._execute_signal(Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT",
            price=100.0, amount=2.0, order_type=OrderType.LIMIT,
        ))
        assert engine._position_side == "long"
        assert engine._position_size == pytest.approx(1.0)

        connector.get_order.return_value = full
        engine._process_pending_orders()
        assert engine._position_side == "long"
        assert engine._position_size == pytest.approx(2.0)
        assert len(engine.order_manager.get_trade_history()) == 2

    def test_canceled_order_leaves_tracking(self):
        manager, connector = self._manager()
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.02,
        )
        manager.execute_signal(signal, 10000)
        connector.get_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.CANCELED, filled=0.0,
        )
        assert manager.refresh_tracked_orders() == []
        assert "o1" not in manager._tracked_orders


# ---------------------------------------------------------------------------
# P0-3 / P0-4 order params
# ---------------------------------------------------------------------------


class TestOrderParams:
    def _manager(self, market_type=MarketType.SWAP, position_mode="net"):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01, "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.return_value = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.MARKET, price=100.0, amount=1.0,
            status=OrderStatus.FILLED, filled=1.0,
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=market_type, config_id="demo",
            margin_mode="isolated", position_mode=position_mode,
        )
        manager._connector = connector
        return manager, connector

    def test_hedge_mode_close_long_sends_position_side_long(self):
        manager, connector = self._manager(position_mode="hedge")
        signal = Signal(
            signal_type=SignalType.SELL, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.01,
        )
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        # OKX hedge mode reduces the long position via positionSide=long;
        # reduceOnly is not accepted in hedge mode.
        assert params["positionSide"] == "long"
        assert "reduceOnly" not in params

    def test_hedge_mode_close_short_sends_position_side_short(self):
        manager, connector = self._manager(position_mode="hedge")
        signal = Signal(
            signal_type=SignalType.CLOSE_SHORT, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.01,
        )
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        assert params["positionSide"] == "short"

    def test_net_mode_close_sets_reduce_only(self):
        manager, connector = self._manager(position_mode="net")
        signal = Signal(
            signal_type=SignalType.SELL, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.01,
        )
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        assert params["reduceOnly"] is True
        assert "positionSide" not in params

    def test_spot_order_has_no_exchange_side_stop_loss(self):
        manager, connector = self._manager(market_type=MarketType.SPOT)
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT",
            price=100.0, amount=0.01,
            stop_loss=95.0, take_profit=110.0,
        )
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        assert not params

    def test_derivative_order_attaches_stop_loss_and_take_profit(self):
        manager, connector = self._manager()
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.01,
            stop_loss=95.0, take_profit=110.0,
        )
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        assert params["stopLoss"]["triggerPrice"] == pytest.approx(95.0)
        assert params["takeProfit"]["triggerPrice"] == pytest.approx(110.0)


# ---------------------------------------------------------------------------
# P0-5 risk configuration and frequency limits
# ---------------------------------------------------------------------------


class TestRiskFrequencyAndEmergency:
    def test_risk_config_is_loaded_from_settings(self, monkeypatch):
        from config.settings import settings
        monkeypatch.setitem(settings._config.setdefault("risk", {}), "stop_loss_pct", 0.02)
        monkeypatch.setitem(settings._config["risk"], "max_orders_per_minute", 5)
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        assert engine.risk_manager.stop_loss_pct == pytest.approx(0.02)
        assert engine.risk_manager.max_orders_per_minute == 5

    def test_order_rate_limit_rejects_after_cap(self):
        rm = RiskManager({"max_orders_per_minute": 2})
        rm.update_equity(10000)
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=100)
        assert rm.check_signal(signal, 10000).approved
        rm.record_order()
        assert rm.check_signal(signal, 10000).approved
        rm.record_order()
        rejected = rm.check_signal(signal, 10000)
        assert not rejected.approved
        assert "rate limit" in rejected.reason.lower()

    def test_order_cooldown_rejects_immediate_second_order(self):
        rm = RiskManager({"order_cooldown_seconds": 60})
        rm.update_equity(10000)
        rm.record_order()
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=100)
        rejected = rm.check_signal(signal, 10000)
        assert not rejected.approved
        assert "cooldown" in rejected.reason.lower()

    def test_price_deviation_guard(self):
        rm = RiskManager({"max_price_deviation_pct": 0.05})
        rm.update_equity(10000)
        rm.reference_price = 100.0
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=120.0)
        rejected = rm.check_signal(signal, 10000)
        assert not rejected.approved
        assert "deviat" in rejected.reason.lower()

    def test_open_order_updates_risk_count_and_blocks_next_entry(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01, "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        open_order = Order(
            id="open-1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.OPEN, filled=0.0,
        )
        connector.create_order.return_value = open_order
        connector.get_order.return_value = open_order
        risk = RiskManager({"max_open_orders": 1})
        manager = OrderManager(
            exchange_id="okx", risk_manager=risk, dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector

        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=100.0, amount=0.02, order_type=OrderType.LIMIT,
        )
        first = manager.execute_signal(signal, 10000)
        assert first.success
        assert risk.get_status()["open_orders"] == 1

        second = manager.execute_signal(Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=101.0, amount=0.02, order_type=OrderType.LIMIT,
        ), 10000)
        assert not second.success
        assert "max open orders" in second.error.lower()
        assert connector.create_order.call_count == 1

        full = Order(
            id="open-1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.FILLED, filled=2.0,
        )
        connector.get_order.return_value = full
        manager.refresh_tracked_orders()
        assert risk.get_status()["open_orders"] == 0

    def test_engine_blocks_signal_while_an_order_is_pending(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.has_pending_orders = Mock(return_value=True)
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT",
            price=100.0, amount=0.01,
        )
        assert engine._can_execute_signal(signal) is False

    def test_emergency_stop_blocks_entries_but_allows_closes(self):
        rm = RiskManager({"emergency_stop": True})
        rm.update_equity(10000)
        buy = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=100, amount=0.01)
        assert not rm.check_signal(buy, 10000).approved
        sell = Signal(signal_type=SignalType.SELL, symbol="BTC/USDT", price=100, amount=0.01)
        assert rm.check_signal(sell, 10000).approved

    def test_engine_emergency_stop_toggles_risk_manager(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        engine.set_emergency_stop(True)
        assert engine.risk_manager.emergency_stop is True
        engine.set_emergency_stop(False)
        assert engine.risk_manager.emergency_stop is False


# ---------------------------------------------------------------------------
# P0-6 locking
# ---------------------------------------------------------------------------


class TestEngineConcurrency:
    def test_engine_has_lock_protecting_state(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        assert hasattr(engine, "_lock")
        assert isinstance(engine._lock, type(threading.RLock()))

    def test_concurrent_tick_and_portfolio_update_do_not_race(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        engine.order_manager.storage = None
        engine._running = True
        engine._update_portfolio = lambda: None  # avoid DB writes
        monkeypatch.setattr(
            engine.data_manager, "get_latest_candles",
            lambda *a, **k: pd.DataFrame(
                {"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
                index=pd.DatetimeIndex([datetime.now() - timedelta(minutes=10)]),
            ),
        )
        errors = []

        def worker():
            try:
                for _ in range(20):
                    engine._on_tick()
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        assert errors == []


# ---------------------------------------------------------------------------
# P0-7 reconciliation and persistence
# ---------------------------------------------------------------------------


class TestReconciliation:
    def test_sync_position_retries_after_failure(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        calls = {"count": 0}

        def flaky_update():
            calls["count"] += 1
            if calls["count"] == 1:
                raise ConnectionError("network down")
            snapshot = Mock(is_stale=False)
            snapshot.positions = []
            snapshot.total_equity = 10000.0
            return snapshot

        monkeypatch.setattr(engine.portfolio_tracker, "update", flaky_update)
        engine._sync_position_from_exchange()
        assert engine._position_synced is False
        engine._sync_position_from_exchange()
        assert engine._position_synced is True
        assert calls["count"] == 2

    def test_stale_portfolio_snapshot_does_not_clear_position(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        engine._position_side = "long"
        engine._position_size = 0.01
        engine._entry_price = 100.0
        snapshot = Mock(is_stale=True, positions=[], total_equity=0.0)
        monkeypatch.setattr(engine.portfolio_tracker, "update", lambda: snapshot)
        engine._sync_position_from_exchange(force=True)
        assert engine._position_side == "long"
        assert engine._position_size == pytest.approx(0.01)

    def test_close_short_fill_clears_short_without_opening_long(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(engine, "_update_portfolio", lambda: None)
        monkeypatch.setattr(engine.portfolio_tracker, "get_total_equity", lambda: 10000.0)
        engine._position_side = "short"
        engine._position_size = 0.02
        engine._entry_price = 100.0
        engine._entry_fee = 0.0
        engine.strategy.state.position_side = "short"
        engine.strategy.state.position_size = 0.02
        engine.strategy.state.entry_price = 100.0

        engine._execute_signal(Signal(
            signal_type=SignalType.CLOSE_SHORT, symbol="BTC/USDT", price=90.0,
        ))

        assert engine._position_side is None
        assert engine._position_size == 0.0
        assert engine._entry_price == 0.0
        assert engine.strategy.state.position_side is None
        assert engine.strategy.state.position_size == 0.0
        close_fee = 90.0 * 0.02 * 0.001
        assert engine.risk_manager._daily_pnl == pytest.approx(
            (100.0 - 90.0) * 0.02 - close_fee
        )

    def test_stale_portfolio_snapshot_does_not_erase_positions_or_seed_equity(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        engine.storage.save_position_snapshots(None, [{
            "symbol": "BTC/USDT", "side": "long", "size": 0.01,
            "entry_price": 100.0, "mark_price": 100.0,
            "unrealized_pnl": 0.0, "leverage": 1,
        }])
        snapshot = Mock(
            is_stale=True, positions=[], total_equity=10000.0,
            available_balance=0.0, unrealized_pnl=0.0,
        )
        monkeypatch.setattr(engine.portfolio_tracker, "update", lambda: snapshot)

        engine._update_portfolio_locked()

        positions = engine.storage.get_position_snapshots(None)
        assert len(positions) == 1
        assert positions[0]["symbol"] == "BTC/USDT"
        assert positions[0]["size"] == pytest.approx(0.01)
        assert engine.storage.get_equity_snapshots(None) == []
        assert engine._initial_equity_known is False

    def test_sync_open_orders_adopts_existing_orders_into_tracking(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {"contractSize": 0.01}
        connector.get_open_orders.return_value = [Order(
            id="adopted-1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=100.0, amount=2.0,
            status=OrderStatus.OPEN, filled=0.0,
        )]
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        manager.sync_open_orders("BTC/USDT:USDT")
        assert "adopted-1" in manager._open_orders
        assert "adopted-1" in manager._tracked_orders
        assert manager.has_pending_orders() is True

    def test_startup_reconcile_syncs_open_orders_and_persisted_state(self, monkeypatch, tmp_path):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        engine._state_path = tmp_path / "engine_state.json"
        engine._state_path.write_text(
            '{"symbol": "BTC/USDT", "last_bar_time": "2026-01-01 00:00:00"}'
        )
        engine.order_manager.sync_open_orders = Mock()
        engine._sync_position_from_exchange = Mock()
        engine._reconcile_with_exchange()
        engine.order_manager.sync_open_orders.assert_called_once_with("BTC/USDT")
        engine._sync_position_from_exchange.assert_called_once_with(force=True)
        assert engine._last_bar_time == pd.Timestamp("2026-01-01 00:00:00")

    def test_restored_bar_time_is_comparable_with_incoming_candles(self, monkeypatch, tmp_path):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        bar_time = (datetime.now() - timedelta(minutes=10)).replace(second=0, microsecond=0)
        engine._state_path = tmp_path / "engine_state.json"
        engine._state_path.write_text(
            f'{{"symbol": "BTC/USDT", "last_bar_time": "{pd.Timestamp(bar_time)}"}}'
        )
        engine.order_manager.sync_open_orders = Mock()
        engine._sync_position_from_exchange = Mock()
        engine._reconcile_with_exchange()

        engine._sync_position_from_exchange = lambda *a, **k: None
        engine._running = True
        engine._update_portfolio = lambda: None
        df = pd.DataFrame(
            {"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
            index=pd.DatetimeIndex([bar_time]),
        )
        monkeypatch.setattr(engine.data_manager, "get_latest_candles", lambda *a, **k: df)
        result = engine._on_tick()
        assert result is not None
        assert result.get("skipped") == "no_new_bar"

    def test_persist_state_writes_json(self, tmp_path):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        engine._state_path = tmp_path / "state.json"
        engine._persist_state()
        data = engine._load_persisted_state()
        assert data["symbol"] == "BTC/USDT"
        assert data["timeframe"] == "5m"

    def test_update_trade_status_updates_row(self, tmp_path):
        from data.storage import DataStorage
        storage = DataStorage(
            storage_type="sqlite",
            sqlite_path=str(tmp_path / "status.db"),
            csv_path=str(tmp_path / "csv"),
        )
        storage.save_trade(
            "okx", "BTC/USDT", "o1", "buy", price=100.0, amount=0.01,
            cost=1.0, status="open",
        )
        storage.update_trade_status("o1", status="filled", amount=0.02, fee=0.1)
        row = storage.get_trade_history(limit=10)["trades"][0]
        assert row["status"] == "filled"
        assert row["amount"] == pytest.approx(0.02)
        assert row["fee"] == pytest.approx(0.1)


# ---------------------------------------------------------------------------
# P0-8 / P1-1 market data freshness and closed candles
# ---------------------------------------------------------------------------


class TestMarketDataFreshness:
    def test_latest_candles_returns_empty_when_exchange_fails(self, monkeypatch):
        from data.manager import DataManager
        manager = DataManager(storage=Mock())
        manager.storage.load_ohlcv.return_value = pd.DataFrame(
            {"close": [1.0]}, index=pd.DatetimeIndex([datetime.now()])
        )
        connector = Mock()
        connector.get_ohlcv.side_effect = ConnectionError("down")
        monkeypatch.setattr(manager, "_create_market_connector", lambda *a, **k: connector)
        df = manager.get_latest_candles("okx", "BTC/USDT", "5m")
        assert df.empty

    def test_latest_candles_uses_public_connector_by_default(self, monkeypatch):
        from data.manager import DataManager
        from exchange.ccxt_connector import ExchangeFactory
        manager = DataManager(storage=Mock())
        public = Mock()
        public.get_ohlcv.return_value = []
        called = {}

        def fake_public(exchange_id, market_type):
            called["public"] = (exchange_id, market_type)
            return public

        monkeypatch.setattr(ExchangeFactory, "create_public", staticmethod(fake_public))
        manager.get_latest_candles("okx", "BTC/USDT", "5m", config_id="demo")
        assert called["public"] == ("okx", MarketType.SPOT)

    def test_closed_candles_drops_forming_candle(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        now = datetime.now()
        # Latest candle opened now -> still forming.
        index = pd.DatetimeIndex([now - timedelta(minutes=10), now])
        data = pd.DataFrame(
            {"close": [1.0, 2.0]}, index=index,
        )
        closed = engine._closed_candles(data)
        assert len(closed) == 1
        assert closed["close"].iloc[-1] == 1.0

    def test_candles_stale_detection(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        old = pd.DataFrame(
            {"close": [1.0]},
            index=pd.DatetimeIndex([datetime.now() - timedelta(hours=1)]),
        )
        fresh = pd.DataFrame(
            {"close": [1.0]},
            index=pd.DatetimeIndex([datetime.now() - timedelta(minutes=6)]),
        )
        assert engine._candles_stale(old) is True
        assert engine._candles_stale(fresh) is False

    def test_tick_skips_same_closed_candle(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=True,
        )
        engine.order_manager.storage = None
        engine._running = True
        closed_ts = datetime.now() - timedelta(minutes=10)
        df = pd.DataFrame(
            {"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
            index=pd.DatetimeIndex([closed_ts]),
        )
        monkeypatch.setattr(engine.data_manager, "get_latest_candles", lambda *a, **k: df)
        monkeypatch.setattr(engine, "_update_portfolio", lambda: None)
        first = engine._on_tick()
        assert first is not None and "skipped" not in first
        second = engine._on_tick()
        assert second["skipped"] == "no_new_bar"


# ---------------------------------------------------------------------------
# P1-2 backtest / live execution consistency
# ---------------------------------------------------------------------------


class TestBacktestConsistency:
    def _prices(self, prices):
        return pd.DataFrame(
            {
                "open": prices, "high": prices, "low": prices,
                "close": prices, "volume": [1.0] * len(prices),
            },
            index=pd.date_range("2026-01-01", periods=len(prices), freq="5min"),
        )

    def test_partial_sell_respects_signal_amount(self):
        from backtest.engine import BacktestEngine
        from strategy.base import BaseStrategy

        class PartialSellStrategy(BaseStrategy):
            def __init__(self):
                super().__init__(name="Partial", params={"symbol": "BTC/USDT"})
                self.calls = 0

            def calculate_indicators(self, data):
                return data

            def generate_signal(self, data):
                self.calls += 1
                if self.calls == 1:
                    return Signal(
                        signal_type=SignalType.BUY, symbol="BTC/USDT",
                        price=100.0, amount=1.0,
                    )
                if self.calls == 2:
                    return Signal(
                        signal_type=SignalType.SELL, symbol="BTC/USDT",
                        price=100.0, amount=0.4,
                    )
                return Signal(signal_type=SignalType.HOLD, symbol="BTC/USDT", price=100.0)

        strategy = PartialSellStrategy()
        engine = BacktestEngine(
            strategy, self._prices([100.0] * 4), initial_capital=10000,
            commission=0.0, slippage=0.0,
            stop_loss_pct=0.0, take_profit_pct=0.0,
        )
        result = engine.run()
        # Remaining position closed at the end, plus the partial sell.
        assert len(result.trades) == 2
        assert result.trades[0].amount == pytest.approx(0.4)
        assert result.trades[1].amount == pytest.approx(0.6)

    def test_backtest_final_capital_matches_closed_trade_after_commission(self):
        from backtest.engine import BacktestEngine
        from strategy.base import BaseStrategy

        class BuyOnceStrategy(BaseStrategy):
            def __init__(self):
                super().__init__(name="BuyOnce", params={"symbol": "BTC/USDT"})
                self.bought = False

            def calculate_indicators(self, data):
                return data

            def generate_signal(self, data):
                if not self.bought:
                    self.bought = True
                    return Signal(
                        signal_type=SignalType.BUY, symbol="BTC/USDT",
                        price=100.0, amount=10.0,
                    )
                return Signal(signal_type=SignalType.HOLD, symbol="BTC/USDT", price=100.0)

        result = BacktestEngine(
            BuyOnceStrategy(), self._prices([100.0, 100.0]),
            initial_capital=10000, commission=0.001, slippage=0.0,
            stop_loss_pct=0.0, take_profit_pct=0.0,
        ).run()

        assert result.final_capital == pytest.approx(9998.0)
        assert result.total_return == pytest.approx(-2.0)
        assert result.total_return_pct == pytest.approx(-0.02)
        assert len(result.trades) == 1
        assert result.trades[0].pnl == pytest.approx(-2.0)
        assert result.trades[0].commission == pytest.approx(2.0)
        assert result.equity_curve[-1]["equity"] == pytest.approx(result.final_capital)

    def test_max_drawdown_pct_uses_peak_at_time_of_drawdown(self):
        from backtest.engine import BacktestEngine
        from strategy.base import BaseStrategy

        class FullSizeBuyAndHold(BaseStrategy):
            def __init__(self):
                super().__init__(name="BuyHold", params={"symbol": "BTC/USDT"})
                self.bought = False

            def calculate_indicators(self, data):
                return data

            def generate_signal(self, data):
                if not self.bought:
                    self.bought = True
                    return Signal(
                        signal_type=SignalType.BUY, symbol="BTC/USDT",
                        price=100.0, amount=100.0,
                    )
                return Signal(signal_type=SignalType.HOLD, symbol="BTC/USDT", price=100.0)

        result = BacktestEngine(
            FullSizeBuyAndHold(), self._prices([100.0, 90.0, 150.0]),
            initial_capital=10000, commission=0.0, slippage=0.0,
            position_size_pct=1.0, stop_loss_pct=0.0, take_profit_pct=0.0,
        ).run()

        assert result.max_drawdown == pytest.approx(1000.0)
        assert result.max_drawdown_pct == pytest.approx(10.0)

    def test_backtest_applies_stop_loss(self):
        from backtest.engine import BacktestEngine
        from strategy.base import BaseStrategy

        class BuyThenHoldStrategy(BaseStrategy):
            def __init__(self):
                super().__init__(name="BuyHold", params={"symbol": "BTC/USDT"})
                self.done = False

            def calculate_indicators(self, data):
                return data

            def generate_signal(self, data):
                if not self.done:
                    self.done = True
                    return Signal(
                        signal_type=SignalType.BUY, symbol="BTC/USDT",
                        price=100.0, amount=1.0,
                    )
                return Signal(signal_type=SignalType.HOLD, symbol="BTC/USDT", price=100.0)

        engine = BacktestEngine(
            BuyThenHoldStrategy(), self._prices([100.0, 100.0, 90.0, 90.0]),
            initial_capital=10000, commission=0.0, slippage=0.0,
            stop_loss_pct=0.05, take_profit_pct=0.0,
        )
        result = engine.run()
        assert len(result.trades) == 1
        assert result.trades[0].pnl == pytest.approx(-10.0)

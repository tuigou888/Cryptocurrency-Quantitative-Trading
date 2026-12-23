from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from core.engine import TradingEngine
from exchange import config_manager
import exchange.ccxt_connector as ccxt_connector
from exchange.base import MarketType
from exchange.ccxt_connector import ExchangeFactory
from execution.order_manager import OrderManager
from risk.manager import RiskManager
from strategy.base import Signal, SignalType
from strategy.grid import GridStrategy
from strategy.ma_cross import MACrossStrategy
from strategy.macd import MACDStrategy


class TestRiskManagerFixes:
    def test_buy_without_amount_is_sized(self):
        rm = RiskManager()
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=50000)
        result = rm.check_signal(signal, 10000)
        assert result.approved
        assert signal.amount == pytest.approx(10000 * 0.1 / 50000)
        assert result.adjusted_amount == pytest.approx(signal.amount)

    def test_daily_start_equity_initialized(self):
        rm = RiskManager()
        rm.update_equity(10000)
        assert rm._daily_start_equity == 10000
        rm.update_pnl(-100)
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT", price=50000)
        assert rm.check_signal(signal, 10000).approved
        rm.update_pnl(-300)
        assert not rm.check_signal(signal, 10000).approved

    def test_closing_signal_allowed_after_daily_loss(self):
        rm = RiskManager()
        rm.update_equity(10000)
        rm.update_pnl(-1000)
        sell = Signal(
            signal_type=SignalType.SELL, symbol="BTC/USDT", price=50000, amount=0.01
        )
        result = rm.check_signal(sell, 9000)
        assert result.approved
        assert sell.amount == 0.01


class TestStrategyFixes:
    def test_macd_bearish_cross_emits_sell_without_position_state(self):
        strategy = MACDStrategy()
        strategy.set_param("symbol", "BTC/USDT")
        df = pd.DataFrame({
            "close": [100.0, 99.0],
            "macd_line": [0.5, 0.2],
            "signal_line": [0.4, 0.3],
            "histogram": [0.1, -0.1],
            "histogram_prev": [0.2, 0.1],
        })
        signal = strategy.generate_signal(df)
        assert signal.signal_type == SignalType.SELL
        assert strategy.state.position_size == 0

    def test_grid_buy_then_sell(self):
        strategy = GridStrategy(grid_num=4, grid_range_pct=0.1, amount_per_grid=0.001)
        strategy.set_param("symbol", "BTC/USDT")
        strategy.set_param("center_price", 100.0)
        strategy.calculate_indicators(pd.DataFrame({
            "close": [100.0], "open": [100.0], "high": [100.0],
            "low": [100.0], "volume": [1.0],
        }))

        def bar(price):
            return pd.DataFrame({
                "close": [price], "open": [price], "high": [price],
                "low": [price], "volume": [1.0],
            })

        buy = strategy.generate_signal(bar(98.0))
        assert buy.signal_type == SignalType.BUY
        sell = strategy.generate_signal(bar(101.0))
        assert sell.signal_type == SignalType.SELL

    def test_backtest_syncs_strategy_state_and_closes_grid(self):
        strategy = GridStrategy(grid_num=4, grid_range_pct=0.1)
        strategy.set_param("symbol", "BTC/USDT")
        strategy.set_param("center_price", 100.0)
        prices = [100.0, 98.0, 101.0, 100.0]
        df = pd.DataFrame({
            "open": prices, "high": prices, "low": prices,
            "close": prices, "volume": [1.0] * len(prices),
        }, index=pd.date_range("2026-01-01", periods=len(prices), freq="5min"))

        result = BacktestEngine(strategy, df, initial_capital=10000).run()
        assert result.total_trades == 1
        assert strategy.state.position_size == 0
        assert strategy.state.position_side is None


class TestSandboxConfigIntegration:
    def teardown_method(self):
        ExchangeFactory.reset()

    def test_factory_create_from_config_uses_sandbox_credentials(self, monkeypatch):
        cfg = {
            "id": "demo",
            "exchange_id": "okx",
            "sandbox": True,
            "market_type": "swap",
            "api_key": "key",
            "secret": "secret",
            "password": "passphrase",
        }
        monkeypatch.setattr(config_manager, "get_exchange_config", lambda cid: cfg)
        captured = {}

        def fake_create(**kwargs):
            captured.update(kwargs)
            return Mock()

        monkeypatch.setattr(ccxt_connector, "create_exchange_instance", fake_create)
        connector = ExchangeFactory.create_from_config("demo")
        assert connector.market_type == MarketType.SWAP
        assert captured["sandbox"] is True
        assert captured["api_key"] == "key"
        assert captured["password"] == "passphrase"

    def test_engine_uses_config_id_and_normalizes_swap_symbol(self, monkeypatch):
        cfg = {
            "id": "demo",
            "exchange_id": "okx",
            "sandbox": True,
            "market_type": "swap",
        }
        monkeypatch.setattr("core.engine.get_exchange_config", lambda cid: cfg)
        engine = TradingEngine(
            exchange_id="binance",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            config_id="demo",
            dry_run=True,
        )
        assert engine.exchange_id == "okx"
        assert engine.market_type == MarketType.SWAP
        assert engine.symbol == "BTC/USDT:USDT"
        assert engine.order_manager.config_id == "demo"
        assert engine.portfolio_tracker.config_id == "demo"

    def test_order_manager_converts_base_amount_to_contracts(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01,
            "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda symbol, amount: round(amount, 2)

        manager = OrderManager(
            exchange_id="okx",
            risk_manager=RiskManager(),
            dry_run=True,
            market_type=MarketType.SWAP,
            config_id="demo",
        )
        manager._connector = connector

        signal = Signal(
            signal_type=SignalType.BUY,
            symbol="BTC/USDT:USDT",
            price=50000,
            amount=0.02,
        )
        result = manager.execute_signal(signal, 10000)
        assert result.success
        assert result.order.amount == pytest.approx(2.0)
        assert result.trade.base_amount == pytest.approx(0.02)
        assert result.trade.contracts == pytest.approx(2.0)


class TestSignalCloseAmounts:
    def test_sell_signal_without_amount_closes_long_position(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            dry_run=True,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(engine, "_update_portfolio", lambda: None)
        monkeypatch.setattr(engine.portfolio_tracker, "get_total_equity", lambda: 10000.0)
        engine._position_side = "long"
        engine._position_size = 0.02
        engine._entry_price = 100.0
        engine.strategy.state.position_side = "long"
        engine.strategy.state.position_size = 0.02
        engine.strategy.state.entry_price = 100.0

        engine._execute_signal(Signal(
            signal_type=SignalType.SELL,
            symbol="BTC/USDT",
            price=105.0,
            reason="Death cross",
        ))

        assert engine._position_side is None
        assert engine._position_size == 0.0
        assert engine._entry_price == 0.0
        history = list(engine.order_manager.get_trade_history())
        assert len(history) == 1
        assert history[0].signal.amount == pytest.approx(0.02)
        assert history[0].base_amount == pytest.approx(0.02)
        close_fee = 105.0 * 0.02 * 0.001
        assert engine.risk_manager._daily_pnl == pytest.approx(
            (105.0 - 100.0) * 0.02 - close_fee
        )
        assert history[0].fee == pytest.approx(close_fee)

    def test_apply_close_amount_keeps_explicit_amount(self):
        engine = TradingEngine(
            exchange_id="binance",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            dry_run=True,
        )
        engine._position_side = "long"
        engine._position_size = 0.02
        signal = Signal(
            signal_type=SignalType.SELL, symbol="BTC/USDT", price=105.0, amount=0.01
        )
        engine._apply_close_amount(signal)
        assert signal.amount == pytest.approx(0.01)

    def test_position_tracks_entry_order_id_and_time(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            dry_run=True,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(engine, "_update_portfolio", lambda: None)
        monkeypatch.setattr(engine.portfolio_tracker, "get_total_equity", lambda: 10000.0)

        engine._execute_signal(Signal(
            signal_type=SignalType.BUY,
            symbol="BTC/USDT",
            price=100.0,
            reason="Golden cross",
        ))

        status_position = engine.get_status()["position"]
        history = list(engine.order_manager.get_trade_history())
        assert len(history) == 1
        assert status_position["order_id"] == history[0].order.id
        assert status_position["order_id"].startswith("DRY_")
        assert status_position["opened_at"] == history[0].timestamp.isoformat()

        # Adding to the same long keeps the opening order/time.
        opening_id = status_position["order_id"]
        opening_time = status_position["opened_at"]
        engine._execute_signal(Signal(
            signal_type=SignalType.BUY,
            symbol="BTC/USDT",
            price=101.0,
            reason="Add to long",
        ))
        added = engine.get_status()["position"]
        assert added["order_id"] == opening_id
        assert added["opened_at"] == opening_time

        # Closing clears both fields.
        engine._execute_signal(Signal(
            signal_type=SignalType.SELL,
            symbol="BTC/USDT",
            price=105.0,
            reason="Death cross",
        ))
        closed = engine.get_status()["position"]
        assert closed["order_id"] is None
        assert closed["opened_at"] is None


class TestPositionUnits:
    def test_engine_syncs_existing_exchange_position(self, monkeypatch):
        from datetime import datetime
        from exchange.base import Position
        from portfolio.tracker import PortfolioSnapshot

        engine = TradingEngine(
            exchange_id="okx",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            dry_run=False,
        )
        snapshot = PortfolioSnapshot(
            timestamp=datetime.now(),
            total_equity=4971.0,
            available_balance=4721.8,
            positions=[Position(
                symbol="BTC/USDT", side="long", size=0.0109, entry_price=45580.7,
            )],
        )
        monkeypatch.setattr(engine.portfolio_tracker, "update", lambda: snapshot)

        engine._sync_position_from_exchange()

        assert engine._position_side == "long"
        assert engine._position_size == pytest.approx(0.0109)
        assert engine._entry_price == pytest.approx(45580.7)
        assert engine.strategy.state.position_side == "long"
        assert engine.strategy.state.position_size == pytest.approx(0.0109)
        assert engine.risk_manager._current_equity == pytest.approx(4971.0)

    def test_connector_converts_contracts_to_base_size(self):
        from exchange.base import MarketType
        from exchange.ccxt_connector import CcxtConnector
        connector = object.__new__(CcxtConnector)
        connector.exchange_id = "okx"
        connector.market_type = MarketType.SWAP
        connector._exchange = Mock()
        connector._exchange.fetch_positions.return_value = [{
            "symbol": "BTC/USDT:USDT",
            "side": "long",
            "contracts": 1.09,
            "contractSize": 0.01,
            "entryPrice": 45580.7,
            "markPrice": 45729.09,
            "unrealizedPnl": 1.62,
            "leverage": 2,
        }]
        positions = connector.get_positions()
        assert len(positions) == 1
        assert positions[0].size == pytest.approx(0.0109)


class TestTradeStorage:
    def test_save_trade_stores_base_amount_and_contracts(self, tmp_path):
        import sqlite3
        from data.storage import DataStorage
        db_path = tmp_path / "trades.db"
        storage = DataStorage(
            storage_type="sqlite",
            sqlite_path=str(db_path),
            csv_path=str(tmp_path / "csv"),
        )
        storage.save_trade(
            "okx", "BTC/USDT:USDT", "order-1", "buy",
            price=45580.7, amount=0.0109, cost=496.83,
            strategy="Golden cross", contracts=1.09,
        )
        conn = sqlite3.connect(db_path)
        try:
            row = conn.execute(
                "SELECT amount, contracts, cost FROM trades WHERE order_id='order-1'"
            ).fetchone()
        finally:
            conn.close()
        assert row == pytest.approx((0.0109, 1.09, 496.83))

    def test_trade_history_pagination_and_fields(self, tmp_path):
        from data.storage import DataStorage
        db_path = tmp_path / "trades.db"
        storage = DataStorage(
            storage_type="sqlite",
            sqlite_path=str(db_path),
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

        first = storage.get_trade_history(limit=1, offset=0)
        assert first["total"] == 2
        assert first["trades"][0]["id"] == "DRY_2"
        assert first["trades"][0]["status"] == "open"

        second = storage.get_trade_history(limit=1, offset=1)
        assert second["trades"][0]["id"] == "order-1"
        assert second["trades"][0]["reason"] == "Golden cross"
        assert second["trades"][0]["config_id"] == "demo"

    def test_dry_run_trade_is_marked_simulated_in_storage(self, tmp_path):
        from data.storage import DataStorage
        from exchange.base import Order, OrderSide, OrderStatus, OrderType
        from execution.order_manager import ExecutedTrade
        from risk.manager import RiskCheckResult
        from strategy.base import Signal, SignalType

        storage = DataStorage(
            storage_type="sqlite",
            sqlite_path=str(tmp_path / "dry.db"),
            csv_path=str(tmp_path / "csv"),
        )
        manager = OrderManager(
            exchange_id="binance", risk_manager=RiskManager(), storage=storage,
            dry_run=True, config_id="demo",
        )
        signal = Signal(
            signal_type=SignalType.SELL, symbol="BTC/USDT", price=90.0, amount=0.02,
            reason="Stop loss triggered",
        )
        order = Order(
            id="DRY_1", symbol="BTC/USDT", side=OrderSide.SELL,
            order_type=OrderType.MARKET, price=90.0, amount=0.02,
            status=OrderStatus.FILLED, filled=0.02, cost=1.8,
        )
        manager._trade_history.append(ExecutedTrade(
            order=order, signal=signal,
            risk_check=RiskCheckResult(approved=True), base_amount=0.02,
        ))
        # Persist via the same path execute_signal uses.
        manager.storage.save_trade(
            exchange="binance", symbol="BTC/USDT", order_id=order.id,
            side=order.side.value, price=order.price, amount=0.02, cost=1.8,
            strategy=signal.reason, contracts=None,
            status=manager._persisted_status(order),
            config_id=manager.config_id, mode=manager._execution_mode(),
        )

        history = manager.storage.get_trade_history(limit=10)["trades"]
        assert history[0]["status"] == "simulated"
        assert history[0]["mode"] == "dry_run"

        sandbox_manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), storage=storage,
            dry_run=False, config_id="demo", sandbox=True,
        )
        assert sandbox_manager._execution_mode() == "sandbox"
        assert sandbox_manager._persisted_status(order) == "filled"

    def test_legacy_dry_orders_are_migrated_to_simulated(self, tmp_path):
        import sqlite3
        from data.storage import DataStorage

        db_path = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("""
                CREATE TABLE trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, exchange TEXT NOT NULL,
                    symbol TEXT NOT NULL, order_id TEXT, side TEXT, price REAL,
                    amount REAL, cost REAL, timestamp TEXT, strategy TEXT
                )
            """)
            conn.execute(
                "INSERT INTO trades (exchange, symbol, order_id, side, price, amount, cost, "
                "timestamp, strategy) VALUES "
                "('binance', 'BTC/USDT', 'DRY_LEGACY', 'sell', 90.0, 0.02, 1.8, "
                "'2026-12-21T11:47:37', 'Stop loss triggered')"
            )
            conn.commit()
        finally:
            conn.close()

        storage = DataStorage(
            storage_type="sqlite", sqlite_path=str(db_path),
            csv_path=str(tmp_path / "csv"),
        )
        trades = storage.get_trade_history(limit=10)["trades"]
        assert trades[0]["status"] == "simulated"
        assert trades[0]["mode"] == "dry_run"


class TestInitialEquityBaseline:
    def test_sandbox_adopts_real_account_equity_as_baseline(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(), symbol="BTC/USDT",
            timeframe="5m", dry_run=False,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(
            engine.portfolio_tracker, "update",
            lambda: type("S", (), {
                "total_equity": 4963.15, "available_balance": 4472.47,
                "positions": [], "unrealized_pnl": 0.0,
            })(),
        )
        engine._update_portfolio()
        assert engine._initial_equity == pytest.approx(4963.15)
        assert engine.get_status()["account"]["initial_equity"] == pytest.approx(4963.15)

    def test_dry_run_keeps_simulated_initial_capital(self):
        engine = TradingEngine(
            exchange_id="binance", strategy=MACrossStrategy(), symbol="BTC/USDT",
            timeframe="5m", dry_run=True,
        )
        engine.order_manager.storage = None
        assert engine._initial_equity == pytest.approx(10000.0)


class TestStopLossExecution:
    def test_stop_loss_closes_long_position(self, monkeypatch):
        engine = TradingEngine(
            exchange_id="binance",
            strategy=MACrossStrategy(),
            symbol="BTC/USDT",
            timeframe="5m",
            dry_run=True,
        )
        engine.order_manager.storage = None
        monkeypatch.setattr(engine, "_update_portfolio", lambda: None)
        engine._position_side = "long"
        engine._position_size = 0.02
        engine._entry_price = 100.0
        engine.strategy.state.position_side = "long"
        engine.strategy.state.position_size = 0.02
        engine.strategy.state.entry_price = 100.0

        engine._check_risk_controls(90.0)

        assert engine._position_side is None
        assert engine._position_size == 0.0
        assert engine._entry_price == 0.0
        assert engine.strategy.state.position_side is None
        close_fee = 90.0 * 0.02 * 0.001
        assert engine.risk_manager._daily_pnl == pytest.approx(
            (90.0 - 100.0) * 0.02 - close_fee
        )


class TestExchangeErrorMessages:
    def test_50123_translated_to_actionable_hint(self):
        from exchange.errors import describe_exchange_error
        msg = describe_exchange_error(
            'okx {"msg":"This API Key does not have trading permission for the Crypto","code":"50123"}'
        )
        assert "币种" in msg
        assert "50123" in msg

    def test_unknown_error_passthrough(self):
        from exchange.errors import describe_exchange_error
        assert describe_exchange_error("boom") == "boom"

    def test_config_manager_invalidates_cached_connector(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
        config_manager.save_exchange_config("demo", {
            "id": "demo", "exchange_id": "okx", "sandbox": True,
            "market_type": "swap", "api_key": "k", "secret": "s", "password": "p",
        })
        fake = Mock()
        monkeypatch.setattr(config_manager, "create_exchange_instance", lambda **kw: fake)
        ExchangeFactory.create_from_config("demo")
        assert any(k.startswith("config_demo_") for k in ExchangeFactory._instances)

        config_manager.save_exchange_config("demo", {
            "id": "demo", "exchange_id": "okx", "sandbox": True,
            "market_type": "swap", "api_key": "k2", "secret": "s2", "password": "p",
        })
        assert not any(k.startswith("config_demo_") for k in ExchangeFactory._instances)


class TestNumpyFloatNormalization:
    def test_order_params_use_plain_floats(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {
            "contractSize": 0.01, "precision": {"amount": 0.01},
        }
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.return_value = Mock(
            id="1", symbol="BTC/USDT:USDT", side="buy",
            order_type="market", price=45000.0, amount=0.1, status="open",
            filled=0.0, remaining=0.1, cost=0.0,
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        signal = Signal(
            signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
            price=np.float64(45000.0), amount=np.float64(0.001),
        )
        rm = RiskManager()
        result = rm.check_signal(signal, 10000)
        assert result.approved
        manager.execute_signal(signal, 10000, risk_check=result)
        kwargs = connector.create_order.call_args.kwargs
        assert type(kwargs["params"]["stopLoss"]["triggerPrice"]) is float
        assert type(kwargs["params"]["takeProfit"]["triggerPrice"]) is float
        assert type(kwargs["amount"]) is float


class TestOrderEnrichment:
    def test_live_order_is_enriched_from_fetch_order(self):
        from exchange.base import Order, OrderSide, OrderType, OrderStatus
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {"contractSize": 0.01, "precision": {"amount": 0.01}}
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        raw_order = Order(
            id="123", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.MARKET, price=0.0, amount=0.0,
            status=OrderStatus.PENDING,
        )
        fetched = Order(
            id="123", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.MARKET, price=45690.3, amount=0.1,
            status=OrderStatus.FILLED, filled=0.1, remaining=0.0, cost=45.69,
        )
        connector.create_order.return_value = raw_order
        connector.get_order.return_value = fetched

        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
                        price=45671.0, amount=0.001)
        result = manager.execute_signal(signal, 10000)
        assert result.success
        assert result.order.status == OrderStatus.FILLED
        assert result.order.price == pytest.approx(45690.3)
        assert result.order.amount == pytest.approx(0.1)
        assert result.order.filled == pytest.approx(0.1)
        assert result.trade.base_amount == pytest.approx(0.001)
        assert result.trade.contracts == pytest.approx(0.1)

    def test_cancel_order_removes_from_open_orders(self):
        from exchange.base import Order, OrderSide, OrderType, OrderStatus
        connector = Mock()
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
        )
        manager._connector = connector
        order = Order(
            id="o1", symbol="BTC/USDT:USDT", side=OrderSide.BUY,
            order_type=OrderType.LIMIT, price=40000.0, amount=1.0,
            status=OrderStatus.OPEN,
        )
        manager._open_orders["o1"] = order
        assert manager.cancel_order("o1")
        connector.cancel_order.assert_called_once_with("o1", "BTC/USDT:USDT")
        assert "o1" not in manager._open_orders


class TestExchangeTradingSettings:
    def test_config_validates_leverage_and_margin(self, monkeypatch, tmp_path):
        monkeypatch.setattr(config_manager, "CONFIG_FILE", tmp_path / "configs.json")
        saved = config_manager.save_exchange_config("demo", {
            "id": "demo", "exchange_id": "okx", "sandbox": True,
            "market_type": "swap", "api_key": "k", "secret": "s", "password": "p",
            "leverage": 5, "margin_mode": "isolated", "position_mode": "net",
            "default_order_type": "limit",
        })
        assert saved["leverage"] == 5
        assert saved["margin_mode"] == "isolated"
        assert saved["default_order_type"] == "limit"

        listed = config_manager.list_exchange_configs()[0]
        assert listed["leverage"] == 5
        assert listed["margin_mode"] == "isolated"
        assert listed["position_mode"] == "net"

        for bad in (
            {"leverage": 0}, {"leverage": 126}, {"leverage": "abc"},
            {"margin_mode": "cash"}, {"position_mode": "x"},
            {"default_order_type": "stop"},
        ):
            with pytest.raises(ValueError):
                config_manager.update_exchange_config("demo", bad)

    def test_engine_applies_leverage_and_margin_on_start(self, monkeypatch):
        cfg = {
            "id": "demo", "exchange_id": "okx", "sandbox": True,
            "market_type": "swap", "leverage": 5,
            "margin_mode": "isolated", "position_mode": "net",
            "default_order_type": "market",
        }
        monkeypatch.setattr("core.engine.get_exchange_config", lambda cid: cfg)
        engine = TradingEngine(
            exchange_id="okx", strategy=MACrossStrategy(),
            symbol="BTC/USDT", timeframe="5m", dry_run=False, config_id="demo",
        )
        engine.order_manager.storage = None
        calls = []
        connector = Mock()
        connector.set_position_mode.side_effect = lambda hedge, symbol: calls.append(("pos", hedge, symbol))
        connector.set_leverage.side_effect = lambda symbol, leverage, margin_mode=None: calls.append(("lev", symbol, leverage, margin_mode))
        engine.order_manager._connector = connector

        engine._apply_exchange_trading_settings()

        assert calls[0] == ("pos", False, "BTC/USDT:USDT")
        assert calls[1] == ("lev", "BTC/USDT:USDT", 5, "isolated")
        assert engine.risk_manager.leverage == 5
        assert engine.order_manager.leverage == 5
        status = engine.get_status()
        assert status["leverage"] == 5
        assert status["margin_mode"] == "isolated"

    def test_risk_manager_scales_position_size_with_leverage(self):
        rm = RiskManager({"leverage": 5, "max_position_size_pct": 0.1})
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT:USDT", price=50000)
        result = rm.check_signal(signal, 10000)
        assert result.approved
        # 10000 * 10% * 5x = 5000 notional => 0.1 BTC
        assert signal.amount == pytest.approx(0.1)

    def test_risk_manager_exposure_limit_uses_margin_at_high_leverage(self):
        rm = RiskManager({"leverage": 10, "max_position_size_pct": 0.1})
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT:USDT", price=50000)
        result = rm.check_signal(signal, 10000)
        assert result.approved
        # 10000 * 10% margin * 10x = 10000 notional => 0.2 BTC
        assert signal.amount == pytest.approx(0.2)

    def test_order_manager_sends_margin_mode_for_derivatives(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {"contractSize": 0.01, "precision": {"amount": 0.01}}
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.return_value = Mock(
            id="1", symbol="BTC/USDT:USDT", side="buy",
            order_type="market", price=45000.0, amount=0.1, status="open",
            filled=0.0, remaining=0.1, cost=0.0,
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
            leverage=5, margin_mode="isolated", position_mode="net",
        )
        manager._connector = connector
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
                        price=45000.0, amount=0.01)
        result = manager.execute_signal(signal, 10000)
        assert result.success
        params = connector.create_order.call_args.kwargs["params"]
        assert params["marginMode"] == "isolated"
        assert "positionSide" not in params

    def test_order_manager_hedge_mode_sets_position_side(self):
        connector = Mock()
        connector.exchange = Mock()
        connector.exchange.load_markets.return_value = None
        connector.exchange.market.return_value = {"contractSize": 0.01, "precision": {"amount": 0.01}}
        connector.exchange.amount_to_precision.side_effect = lambda s, a: round(a, 2)
        connector.create_order.return_value = Mock(
            id="2", symbol="BTC/USDT:USDT", side="buy",
            order_type="market", price=45000.0, amount=0.1, status="open",
            filled=0.0, remaining=0.1, cost=0.0,
        )
        manager = OrderManager(
            exchange_id="okx", risk_manager=RiskManager(), dry_run=False,
            market_type=MarketType.SWAP, config_id="demo",
            leverage=3, margin_mode="isolated", position_mode="hedge",
        )
        manager._connector = connector
        signal = Signal(signal_type=SignalType.BUY, symbol="BTC/USDT:USDT",
                        price=45000.0, amount=0.01)
        manager.execute_signal(signal, 10000)
        params = connector.create_order.call_args.kwargs["params"]
        assert params["marginMode"] == "isolated"
        assert params["positionSide"] == "long"

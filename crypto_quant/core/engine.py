import time
import signal as sig
from datetime import datetime
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler

from core.event_bus import EventBus, Event, EventType
from exchange.base import MarketType
from exchange.ccxt_connector import ExchangeFactory
from strategy.base import BaseStrategy, SignalType
from risk.manager import RiskManager
from execution.order_manager import OrderManager, OrderResult
from portfolio.tracker import PortfolioTracker
from data.manager import DataManager
from data.storage import DataStorage
from notification.notifier import Notifier
from config.settings import settings
from utils.logger import logger
from config.constants import TradingConstants


class TradingEngine:
    def __init__(self, exchange_id: str, strategy: BaseStrategy,
                 symbol: str = TradingConstants.DEFAULT_SYMBOL, timeframe: str = "1h",
                 market_type: MarketType = MarketType.SPOT,
                 dry_run: bool = True):
        self.exchange_id = exchange_id
        self.strategy = strategy
        self.symbol = symbol
        self.timeframe = timeframe
        self.market_type = market_type
        self.dry_run = dry_run

        strategy.set_param("symbol", symbol)
        strategy.set_param("timeframe", timeframe)

        self.event_bus = EventBus()
        self.storage = DataStorage()
        self.data_manager = DataManager(self.storage)
        self.risk_manager = RiskManager()
        self.notifier = Notifier()

        self.order_manager = OrderManager(
            exchange_id=exchange_id,
            risk_manager=self.risk_manager,
            storage=self.storage,
            dry_run=dry_run,
            market_type=market_type,
        )

        self.portfolio_tracker = PortfolioTracker(exchange_id, market_type)

        self._running = False
        self._stopped = False
        self._scheduler = BackgroundScheduler()
        self._position_side = None
        self._position_size = 0.0
        self._entry_price = 0.0

        # Wire up EventBus subscribers
        self.event_bus.subscribe(EventType.SIGNAL, self._on_signal_event)
        self.event_bus.subscribe(EventType.ORDER_FILLED, self._on_order_filled_event)
        self.event_bus.subscribe(EventType.TICK, self._on_tick_event)
        self.event_bus.subscribe(EventType.ERROR, self._on_error_event)

    def _on_signal_event(self, event):
        """Handle SIGNAL events - notify and log."""
        data = event.data
        logger.info(
            f"Signal: {data.get('type')} {data.get('symbol')} @ {data.get('price')} - {data.get('reason')}"
        )
        self.notifier.notify_strategy_signal(
            self.strategy.name,
            data.get("type", ""),
            data.get("symbol", ""),
            data.get("reason", ""),
        )

    def _on_order_filled_event(self, event):
        """Handle ORDER_FILLED events - update portfolio and notify."""
        data = event.data
        logger.info(
            f"Order filled: {data.get('side')} {data.get('amount')} {data.get('symbol')} @ {data.get('price')}"
        )
        self.notifier.notify_trade(
            data.get("side", ""),
            data.get("symbol", ""),
            data.get("amount", 0),
            data.get("price", 0),
        )

    def _on_tick_event(self, event):
        """Handle TICK events - log price updates."""
        data = event.data
        logger.debug(f"Tick: {data.get('symbol')} @ {data.get('price')}")

    def _on_error_event(self, event):
        """Handle ERROR events - log and notify."""
        data = event.data
        logger.error(f"Trading error: {data.get('error')}")
        self.notifier.notify_risk_alert(
            f"Error during trading: {data.get('error')}", level="critical",
        )

    def start(self):
        if self._stopped:
            logger.warning("Cannot restart trading engine after shutdown")
            return

        logger.info(
            f"Starting trading engine: {self.strategy.name} | "
            f"{self.exchange_id}/{self.symbol}/{self.timeframe} | "
            f"Mode: {'DRY RUN' if self.dry_run else 'LIVE'}"
        )

        self._running = True
        self.event_bus.publish(Event(EventType.STRATEGY_START, {
            "strategy": self.strategy.name,
            "symbol": self.symbol,
            "exchange": self.exchange_id,
        }))

        self._scheduler.add_job(
            self._on_tick,
            "interval",
            minutes=self._timeframe_to_minutes(),
            id="trading_tick",
            replace_existing=True,
        )
        self._scheduler.add_job(
            self._update_portfolio,
            "interval",
            minutes=5,
            id="portfolio_update",
            replace_existing=True,
        )
        self._scheduler.start()

        logger.info(f"Scheduler started, tick interval: {self._timeframe_to_minutes()} min")

        try:
            while self._running:
                time.sleep(1)
        except (KeyboardInterrupt, SystemExit):
            self.stop()

    def shutdown(self):
        """Gracefully shutdown the trading engine."""
        if self._stopped:
            logger.info("Trading engine already stopped")
            return

        logger.info("Gracefully shutting down trading engine...")

        # 1. Unsubscribe EventBus handlers to prevent memory leaks
        try:
            self.event_bus.unsubscribe(EventType.SIGNAL, self._on_signal_event)
            self.event_bus.unsubscribe(EventType.ORDER_FILLED, self._on_order_filled_event)
            self.event_bus.unsubscribe(EventType.TICK, self._on_tick_event)
            self.event_bus.unsubscribe(EventType.ERROR, self._on_error_event)
            logger.debug("EventBus handlers unsubscribed")
        except Exception as e:
            logger.warning(f"Error during EventBus cleanup: {e}")

        # 2. Cancel open orders
        try:
            open_orders = self.order_manager.get_open_orders()
            if open_orders:
                logger.info(f"Canceling {len(open_orders)} open orders...")
                for order in open_orders:
                    try:
                        self.order_manager.cancel_order(order.id, self.symbol)
                    except Exception as e:
                        logger.warning(f"Failed to cancel order {order.id}: {e}")
        except Exception as e:
            logger.warning(f"Error during order cleanup: {e}")

        # 3. Save portfolio state
        try:
            state = {
                "strategy": self.strategy.name,
                "symbol": self.symbol,
                "exchange": self.exchange_id,
                "position_side": self._position_side,
                "position_size": self._position_size,
                "entry_price": self._entry_price,
                "timestamp": str(datetime.now()),
            }
            import json
            from pathlib import Path
            state_path = Path(__file__).resolve().parent.parent / "data" / "engine_state.json"
            state_path.parent.mkdir(parents=True, exist_ok=True)
            with open(state_path, "w") as f:
                json.dump(state, f, indent=2)
            logger.info(f"Portfolio state saved to {state_path}")
        except Exception as e:
            logger.warning(f"Failed to save portfolio state: {e}")

        # 4. Call strategy stop hook
        try:
            self.strategy.on_stop()
        except Exception as e:
            logger.warning(f"Strategy on_stop error: {e}")

        # 5. Publish stop event
        self.event_bus.publish(Event(EventType.STRATEGY_STOP, {
            "strategy": self.strategy.name,
            "reason": "graceful_shutdown",
        }))

        # 6. Close scheduler
        self._scheduler.shutdown(wait=False)

        # 7. Mark as stopped
        self._running = False
        self._stopped = True
        logger.info("Trading engine stopped gracefully")

    def stop(self):
        self.shutdown()

    def run_once(self) -> Optional[dict]:
        return self._on_tick()

    def _on_tick(self) -> Optional[dict]:
        if not self._running:
            return None

        try:
            data = self.data_manager.get_latest_candles(
                self.exchange_id, self.symbol, self.timeframe,
                limit=200, market_type=self.market_type,
            )

            if data.empty:
                logger.warning("No data available")
                return None

            self.strategy.on_bar(data)

            self.event_bus.publish(Event(EventType.TICK, {
                "symbol": self.symbol,
                "price": data["close"].iloc[-1],
                "timestamp": str(data.index[-1]),
            }))

            signal = self.strategy.on_tick(data)

            if signal and signal.signal_type != SignalType.HOLD:
                self.event_bus.publish(Event(EventType.SIGNAL, {
                    "type": signal.signal_type.value,
                    "symbol": signal.symbol,
                    "price": signal.price,
                    "reason": signal.reason,
                }))

                equity = self.portfolio_tracker.get_total_equity()
                if equity <= 0:
                    equity = settings.backtest.get("initial_capital", 10000)

                risk_result = self.risk_manager.check_signal(signal, equity)
                if not risk_result.approved:
                    logger.warning(f"Signal rejected by risk manager: {risk_result.reason}")
                    return None

                if risk_result.suggested_stop_loss is not None:
                    signal.stop_loss = risk_result.suggested_stop_loss
                if risk_result.suggested_take_profit is not None:
                    signal.take_profit = risk_result.suggested_take_profit

                order_result = self.order_manager.execute_signal(signal, equity)

                if order_result.success and order_result.trade:
                    self._update_position_from_trade(order_result.trade)

                    self.event_bus.publish(Event(EventType.ORDER_FILLED, {
                        "order_id": order_result.order.id,
                        "side": order_result.order.side.value,
                        "symbol": order_result.order.symbol,
                        "price": order_result.order.price,
                        "amount": order_result.order.amount,
                    }))
                elif not order_result.success:
                    logger.warning(f"Order execution failed: {order_result.error}")
                    self.event_bus.publish(Event(EventType.ERROR, {
                        "error": order_result.error,
                        "signal": signal.signal_type.value,
                        "symbol": signal.symbol,
                    }))

            self._check_risk_controls(data["close"].iloc[-1])

            return {
                "signal": signal.signal_type.value if signal else "hold",
                "price": data["close"].iloc[-1],
                "position": self._position_side,
                "timestamp": str(datetime.now()),
            }

        except Exception as e:
            logger.error(f"Tick error: {e}")
            self.event_bus.publish(Event(EventType.ERROR, {"error": str(e)}))
            return None

    def _update_portfolio(self):
        try:
            snapshot = self.portfolio_tracker.update()
            self.risk_manager.update_equity(snapshot.total_equity)
            self.risk_manager.update_exposure(
                sum(p.size * p.mark_price for p in snapshot.positions)
            )
        except Exception as e:
            logger.error(f"Portfolio update error: {e}")

    def _update_position_from_trade(self, trade):
        from exchange.base import OrderSide
        if trade.order.side == OrderSide.BUY:
            self._position_side = "long"
            self._position_size += trade.order.amount
            if self._entry_price == 0:
                self._entry_price = trade.order.price
        elif trade.order.side == OrderSide.SELL:
            if self._position_side == "long":
                pnl = (trade.order.price - self._entry_price) * self._position_size
                self.risk_manager.update_pnl(pnl)
                self._position_side = None
                self._position_size = 0.0
                self._entry_price = 0.0

    def _check_risk_controls(self, current_price: float):
        if self._position_side == "long" and self._entry_price > 0:
            if self.risk_manager.check_stop_loss(self._entry_price, current_price, "long"):
                self.notifier.notify_risk_alert(
                    f"Stop loss triggered for {self.symbol}: entry={self._entry_price:.2f}, current={current_price:.2f}",
                    level="critical",
                )
            elif self.risk_manager.check_take_profit(self._entry_price, current_price, "long"):
                self.notifier.notify_risk_alert(
                    f"Take profit target reached for {self.symbol}: entry={self._entry_price:.2f}, current={current_price:.2f}",
                    level="info",
                )

    def _timeframe_to_minutes(self) -> int:
        mapping = {
            "1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
            "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720,
            "1d": 1440, "1w": 10080,
        }
        return mapping.get(self.timeframe, 60)

    def get_status(self) -> dict:
        return {
            "running": self._running,
            "dry_run": self.dry_run,
            "exchange": self.exchange_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "strategy": self.strategy.info(),
            "risk": self.risk_manager.get_status(),
            "position": {
                "side": self._position_side,
                "size": self._position_size,
                "entry_price": self._entry_price,
            },
            "open_orders": len(self.order_manager.get_open_orders()),
            "trade_history_count": len(self.order_manager.get_trade_history()),
        }

import time
import signal as sig
from datetime import datetime
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler

from core.event_bus import EventBus, Event, EventType
from exchange.base import MarketType, OrderStatus
from exchange.ccxt_connector import ExchangeFactory
from exchange.config_manager import get_exchange_config, market_type_from_config
from exchange.factory import normalize_symbol
from strategy.base import BaseStrategy, Signal, SignalType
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
                 dry_run: bool = True,
                 config_id: Optional[str] = None):
        self.config_id = config_id
        self.sandbox = False
        if config_id:
            cfg = get_exchange_config(config_id)
            if not cfg:
                raise ValueError(f"Exchange config '{config_id}' not found")
            exchange_id = cfg.get("exchange_id") or exchange_id
            market_type = market_type_from_config(cfg)
            self.sandbox = cfg.get("sandbox") is True

        self.exchange_id = exchange_id
        self.strategy = strategy
        self.symbol = normalize_symbol(symbol, market_type)
        self.timeframe = timeframe
        self.market_type = market_type
        self.dry_run = dry_run

        strategy.set_param("symbol", self.symbol)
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
            config_id=config_id,
            sandbox=self.sandbox,
        )

        self.portfolio_tracker = PortfolioTracker(
            exchange_id, market_type, config_id=config_id
        )

        self._running = False
        self._stopped = False
        self._scheduler = BackgroundScheduler()
        self._position_side = None
        self._position_size = 0.0
        self._entry_price = 0.0
        self._position_synced = False
        self._last_error = None
        self._latest_price = 0.0
        self._last_signal = "hold"
        self._last_tick_at = None
        # Dry-run simulates from the configured capital; sandbox/live must use
        # the real account equity as the return baseline instead of 10000.
        self._initial_equity = float(settings.backtest.get("initial_capital", 10000))
        self._initial_equity_known = dry_run
        self._last_equity = self._initial_equity
        self._realized_pnl = 0.0
        self._last_available_balance = 0.0
        self._last_unrealized_pnl = 0.0
        self._last_position_value = 0.0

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
        contracts = data.get("contracts")
        contracts_text = f" ({contracts} contracts)" if contracts is not None else ""
        logger.info(
            f"Order filled: {data.get('side')} {data.get('amount')} {data.get('symbol')}"
            f"{contracts_text} @ {data.get('price')}"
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
        self._last_error = data.get("error")
        logger.error(f"Trading error: {data.get('error')}")
        self.notifier.notify_risk_alert(
            f"Error during trading: {data.get('error')}", level="critical",
        )

    def start(self, run_immediately: bool = False):
        if self._stopped:
            logger.warning("Cannot restart trading engine after shutdown")
            return

        mode = "DRY RUN" if self.dry_run else ("SANDBOX" if self.sandbox else "LIVE")
        logger.info(
            f"Starting trading engine: {self.strategy.name} | "
            f"{self.exchange_id}/{self.symbol}/{self.timeframe} | "
            f"Mode: {mode}"
        )

        self._running = True
        self._persist_equity_snapshot()
        self.event_bus.publish(Event(EventType.STRATEGY_START, {
            "strategy": self.strategy.name,
            "symbol": self.symbol,
            "exchange": self.exchange_id,
        }))

        if run_immediately:
            self._scheduler.add_job(
                self._on_tick,
                "date",
                run_date=datetime.now(),
                id="trading_tick_initial",
                replace_existing=True,
            )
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
            self._persist_equity_snapshot()
            self._record_position_snapshot(self._latest_price or self._entry_price)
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
        try:
            if self._scheduler.running:
                self._scheduler.shutdown(wait=False)
        except Exception as e:
            logger.warning(f"Error shutting down scheduler: {e}")

        # 7. Mark as stopped
        self._running = False
        self._stopped = True
        logger.info("Trading engine stopped gracefully")

    def stop(self):
        self.shutdown()

    def run_once(self) -> Optional[dict]:
        return self._on_tick()

    def _sync_position_from_exchange(self) -> None:
        """Load an existing exchange position when the engine starts live."""
        if self._position_synced:
            return
        self._position_synced = True
        if self.dry_run:
            return
        try:
            snapshot = self.portfolio_tracker.update()
            position = next(
                (p for p in snapshot.positions if p.symbol == self.symbol and p.size > 0),
                None,
            )
            if not position:
                return
            self._position_side = position.side or None
            self._position_size = float(position.size)
            self._entry_price = float(position.entry_price)
            self.risk_manager.update_equity(snapshot.total_equity)
            self._ensure_initial_equity(snapshot.total_equity)
            self.strategy.state.position_side = self._position_side
            self.strategy.state.position_size = self._position_size
            self.strategy.state.entry_price = self._entry_price
            logger.info(
                f"Synced existing position from exchange: {self.symbol} "
                f"{self._position_side} size={self._position_size:.8f} "
                f"entry={self._entry_price:.2f}"
            )
        except Exception as e:
            logger.warning(f"Failed to sync position from exchange: {e}")

    def _on_tick(self) -> Optional[dict]:
        if not self._running:
            return None

        try:
            self._sync_position_from_exchange()
            data = self.data_manager.get_latest_candles(
                self.exchange_id, self.symbol, self.timeframe,
                limit=200, market_type=self.market_type,
                config_id=self.config_id,
            )

            if data.empty:
                self._last_error = "无法获取行情数据，请检查交易对与网络连接"
                logger.warning("No data available")
                return None

            self.strategy.on_bar(data)

            self.event_bus.publish(Event(EventType.TICK, {
                "symbol": self.symbol,
                "price": data["close"].iloc[-1],
                "timestamp": str(data.index[-1]),
            }))

            signal = self.strategy.on_tick(data)

            price = float(data["close"].iloc[-1])
            self._latest_price = price
            self._last_signal = signal.signal_type.value if signal else "hold"
            self._last_tick_at = datetime.now().isoformat()

            if signal and signal.signal_type != SignalType.HOLD:
                self.event_bus.publish(Event(EventType.SIGNAL, {
                    "type": signal.signal_type.value,
                    "symbol": signal.symbol,
                    "price": signal.price,
                    "reason": signal.reason,
                }))

                if self._can_execute_signal(signal):
                    self._execute_signal(signal)
                else:
                    logger.info(
                        f"Ignoring {signal.signal_type.value} signal: "
                        f"current position is {self._position_side or 'flat'}"
                    )

            self._check_risk_controls(price)
            self._record_position_snapshot(price)

            self._last_error = None
            return {
                "signal": signal.signal_type.value if signal else "hold",
                "price": price,
                "position": self._position_side,
                "timestamp": str(datetime.now()),
            }

        except Exception as e:
            logger.error(f"Tick error: {e}")
            self.event_bus.publish(Event(EventType.ERROR, {"error": str(e)}))
            return None

    def _current_equity(self) -> float:
        """Return account equity; dry-run tracks a local simulated balance."""
        if self.dry_run:
            mark = float(self._latest_price or self._entry_price or 0)
            if self._position_side and self._position_size > 0 and self._entry_price > 0:
                if self._position_side == "long":
                    unrealized = (mark - self._entry_price) * self._position_size
                else:
                    unrealized = (self._entry_price - mark) * self._position_size
            else:
                unrealized = 0.0
            self._last_unrealized_pnl = unrealized
            position_cost = (
                self._entry_price * self._position_size
                if self._position_side and self._position_size > 0
                else 0.0
            )
            self._last_available_balance = max(
                self._initial_equity + self._realized_pnl - position_cost, 0.0
            )
            self._last_equity = self._initial_equity + self._realized_pnl + unrealized
            return self._last_equity
        risk = self.risk_manager.get_status()
        equity = float(risk.get("current_equity") or self._last_equity or 0.0)
        if equity <= 0:
            equity = self._last_equity or self._initial_equity
        self._last_equity = equity
        return equity

    def _ensure_initial_equity(self, equity: float) -> None:
        """Adopt the account baseline for sandbox/live returns once.

        A backtest-style default (10000) would make a real demo account look
        like a -50% drawdown. Prefer a previously persisted baseline, then the
        first observed equity.
        """
        if self._initial_equity_known:
            return
        persisted = 0.0
        try:
            snapshots = self.storage.get_equity_snapshots(self.config_id, limit=1)
            if snapshots:
                persisted = float(snapshots[0].get("initial_equity") or 0)
        except Exception as e:
            logger.warning(f"Failed to load initial equity baseline: {e}")
        self._initial_equity = persisted if persisted > 0 else float(equity or 0)
        self._initial_equity_known = self._initial_equity > 0

    def _update_portfolio(self):
        try:
            if self.dry_run:
                self._current_equity()
                self._record_position_snapshot(self._latest_price or self._entry_price)
                self._persist_equity_snapshot()
                return
            snapshot = self.portfolio_tracker.update()
            self.risk_manager.update_equity(snapshot.total_equity)
            position_value = sum(p.size * p.mark_price for p in snapshot.positions)
            self.risk_manager.update_exposure(position_value)
            self._last_equity = float(snapshot.total_equity or 0)
            self._last_available_balance = float(snapshot.available_balance or 0)
            self._last_unrealized_pnl = float(snapshot.unrealized_pnl or 0)
            self._last_position_value = float(position_value or 0)
            self._ensure_initial_equity(self._last_equity)
            self.storage.save_equity_snapshot(
                self.config_id,
                total_equity=self._last_equity,
                available_balance=self._last_available_balance,
                unrealized_pnl=self._last_unrealized_pnl,
                position_value=self._last_position_value,
                initial_equity=self._initial_equity,
            )
            positions = [
                {
                    "symbol": p.symbol,
                    "side": p.side,
                    "size": float(p.size),
                    "entry_price": float(p.entry_price),
                    "mark_price": float(p.mark_price),
                    "unrealized_pnl": float(p.unrealized_pnl),
                    "leverage": int(p.leverage or 1),
                }
                for p in snapshot.positions
            ]
            self.storage.save_position_snapshots(self.config_id, positions)
        except Exception as e:
            logger.error(f"Portfolio update error: {e}")

    def _persist_equity_snapshot(self) -> None:
        """Write the current equity snapshot for the dashboard."""
        equity = float(self._current_equity() or 0.0)
        if equity <= 0:
            return
        self._last_equity = equity
        self.storage.save_equity_snapshot(
            self.config_id,
            total_equity=equity,
            available_balance=self._last_available_balance,
            unrealized_pnl=self._last_unrealized_pnl,
            position_value=self._last_position_value,
            initial_equity=self._initial_equity,
        )

    def _record_position_snapshot(self, current_price: float) -> None:
        """Persist the engine's in-memory position so the dashboard can show it."""
        try:
            positions = []
            if self._position_side and self._position_size > 0:
                mark = float(current_price or self._latest_price or self._entry_price)
                if self._position_side == "long":
                    unrealized = (mark - self._entry_price) * self._position_size
                else:
                    unrealized = (self._entry_price - mark) * self._position_size
                positions.append({
                    "symbol": self.symbol,
                    "side": self._position_side,
                    "size": self._position_size,
                    "entry_price": self._entry_price,
                    "mark_price": mark,
                    "unrealized_pnl": unrealized,
                    "leverage": 1,
                })
                self._last_position_value = mark * self._position_size
                self._last_unrealized_pnl = unrealized
            else:
                self._last_position_value = 0.0
                self._last_unrealized_pnl = 0.0
            self.storage.save_position_snapshots(self.config_id, positions)
        except Exception as e:
            logger.warning(f"Failed to persist position snapshot: {e}")

    def _can_execute_signal(self, signal: Signal) -> bool:
        """Guard against opening duplicate longs or shorting while flat."""
        if signal.signal_type == SignalType.BUY:
            return self._position_side != "long"
        if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG):
            return self._position_side == "long"
        if signal.signal_type == SignalType.CLOSE_SHORT:
            return self._position_side == "short"
        return False

    def _apply_close_amount(self, signal: Signal) -> None:
        """Fill in the position size for close signals that omit an amount."""
        if signal.amount is not None and float(signal.amount) > 0:
            return
        if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG):
            if self._position_side == "long" and self._position_size > 0:
                signal.amount = float(self._position_size)
        elif signal.signal_type == SignalType.CLOSE_SHORT:
            if self._position_side == "short" and self._position_size > 0:
                signal.amount = float(self._position_size)

    def _execute_signal(self, signal: Signal) -> None:
        self._apply_close_amount(signal)
        equity = self.portfolio_tracker.get_total_equity()
        if equity <= 0:
            self._update_portfolio()
            equity = self.portfolio_tracker.get_total_equity()
        if equity <= 0:
            equity = settings.backtest.get("initial_capital", 10000)

        risk_result = self.risk_manager.check_signal(signal, equity)
        if not risk_result.approved:
            logger.warning(f"Signal rejected by risk manager: {risk_result.reason}")
            return

        if risk_result.suggested_stop_loss is not None:
            signal.stop_loss = risk_result.suggested_stop_loss
        if risk_result.suggested_take_profit is not None:
            signal.take_profit = risk_result.suggested_take_profit

        order_result = self.order_manager.execute_signal(
            signal, equity, risk_check=risk_result
        )

        if order_result.success and order_result.trade:
            order = order_result.order
            if order.status == OrderStatus.FILLED:
                self._update_position_from_trade(order_result.trade)
                self.event_bus.publish(Event(EventType.ORDER_FILLED, {
                    "order_id": order.id,
                    "side": order.side.value,
                    "symbol": order.symbol,
                    "price": order.price,
                    "amount": order_result.trade.base_amount or order.amount,
                    "contracts": order_result.trade.contracts,
                }))
            else:
                logger.info(
                    f"Order submitted and not filled yet: {order.id} "
                    f"{order.side.value} {order.amount} {order.symbol} "
                    f"(status={order.status.value})"
                )
        elif not order_result.success:
            logger.warning(f"Order execution failed: {order_result.error}")
            self.event_bus.publish(Event(EventType.ERROR, {
                "error": order_result.error,
                "signal": signal.signal_type.value,
                "symbol": signal.symbol,
            }))

    def _update_position_from_trade(self, trade):
        from exchange.base import OrderSide
        base_amount = float(getattr(trade, "base_amount", 0) or 0)
        if base_amount <= 0:
            base_amount = float(trade.signal.amount or trade.order.amount)
        trade_price = float(trade.order.price)
        if trade.order.side == OrderSide.BUY:
            if self._position_side != "long":
                self._position_side = "long"
                self._position_size = 0.0
                self._entry_price = trade_price
            elif self._entry_price == 0:
                self._entry_price = trade_price
            self._position_size += base_amount
            self.strategy.state.position_side = "long"
            self.strategy.state.position_size = self._position_size
            self.strategy.state.entry_price = self._entry_price
        elif trade.order.side == OrderSide.SELL:
            if self._position_side == "long":
                close_amount = base_amount or self._position_size
                pnl = float((trade_price - self._entry_price) * close_amount)
                pnl_pct = (
                    (trade_price - self._entry_price) / self._entry_price * 100
                    if self._entry_price > 0 else 0.0
                )
                self.risk_manager.update_pnl(pnl)
                self._realized_pnl += pnl
                self.storage.update_trade_pnl(trade.order.id, pnl, pnl_pct)
                self._position_size = max(self._position_size - close_amount, 0.0)
                if self._position_size <= 1e-12:
                    self._position_side = None
                    self._position_size = 0.0
                    self._entry_price = 0.0
                self.strategy.state.position_side = self._position_side
                self.strategy.state.position_size = self._position_size
                self.strategy.state.entry_price = self._entry_price

    def _close_position(self, current_price: float, reason: str) -> None:
        signal = Signal(
            signal_type=SignalType.SELL,
            symbol=self.symbol,
            price=float(current_price),
            amount=self._position_size or None,
            reason=reason,
        )
        self.event_bus.publish(Event(EventType.SIGNAL, {
            "type": signal.signal_type.value,
            "symbol": signal.symbol,
            "price": signal.price,
            "reason": signal.reason,
        }))
        self._execute_signal(signal)

    def _check_risk_controls(self, current_price: float):
        if self._position_side == "long" and self._entry_price > 0:
            if self.risk_manager.check_stop_loss(self._entry_price, current_price, "long"):
                self.notifier.notify_risk_alert(
                    f"Stop loss triggered for {self.symbol}: entry={self._entry_price:.2f}, current={current_price:.2f}",
                    level="critical",
                )
                self._close_position(current_price, "Stop loss triggered")
            elif self.risk_manager.check_take_profit(self._entry_price, current_price, "long"):
                self.notifier.notify_risk_alert(
                    f"Take profit target reached for {self.symbol}: entry={self._entry_price:.2f}, current={current_price:.2f}",
                    level="info",
                )
                self._close_position(current_price, "Take profit triggered")

    def _timeframe_to_minutes(self) -> int:
        mapping = {
            "1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30,
            "1h": 60, "2h": 120, "4h": 240, "6h": 360, "12h": 720,
            "1d": 1440, "1w": 10080,
        }
        return mapping.get(self.timeframe, 60)

    def get_status(self) -> dict:
        mark_price = float(self._latest_price or self._entry_price or 0)
        if self._position_side and self._position_size > 0:
            if self._position_side == "long":
                unrealized = (mark_price - self._entry_price) * self._position_size
            else:
                unrealized = (self._entry_price - mark_price) * self._position_size
            position_value = mark_price * self._position_size
        else:
            unrealized = 0.0
            position_value = 0.0
        risk = self.risk_manager.get_status()
        total_equity = float(self._current_equity() or 0.0)
        return {
            "running": self._running,
            "dry_run": self.dry_run,
            "sandbox": self.sandbox,
            "config_id": self.config_id,
            "exchange": self.exchange_id,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "strategy": self.strategy.info(),
            "risk": risk,
            "account": {
                "total_equity": total_equity,
                "available_balance": self._last_available_balance,
                "initial_equity": self._initial_equity,
                "unrealized_pnl": self._last_unrealized_pnl or unrealized,
                "position_value": self._last_position_value or position_value,
            },
            "position": {
                "side": self._position_side,
                "size": self._position_size,
                "entry_price": self._entry_price,
                "mark_price": mark_price,
                "unrealized_pnl": self._last_unrealized_pnl or unrealized,
                "unrealized_pnl_pct": (
                    (self._last_unrealized_pnl or unrealized)
                    / (self._entry_price * self._position_size) * 100
                    if self._position_side and self._entry_price > 0 and self._position_size > 0
                    else 0.0
                ),
                "position_value": self._last_position_value or position_value,
                "leverage": 1,
            },
            "last_price": self._latest_price,
            "last_signal": self._last_signal,
            "last_tick_at": self._last_tick_at,
            "open_orders": len(self.order_manager.get_open_orders()),
            "trade_history_count": len(self.order_manager.get_trade_history()),
            "error": self._last_error,
        }

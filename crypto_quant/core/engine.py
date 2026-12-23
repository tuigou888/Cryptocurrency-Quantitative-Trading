import json
import threading
import time
import signal as sig
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
from apscheduler.schedulers.background import BackgroundScheduler

from core.event_bus import EventBus, Event, EventType
from exchange.base import MarketType, OrderStatus, OrderSide
from exchange.ccxt_connector import ExchangeFactory
from exchange.config_manager import get_exchange_config, market_type_from_config
from exchange.factory import normalize_symbol
from strategy.base import BaseStrategy, Signal, SignalType
from risk.manager import RiskManager
from execution.order_manager import OrderManager, OrderResult, ExecutedTrade
from portfolio.tracker import PortfolioTracker
from data.manager import DataManager
from data.storage import DataStorage
from notification.notifier import Notifier
from config.settings import settings
from utils.logger import logger
from config.constants import TradingConstants


RISK_CONFIG_KEYS = (
    "max_position_size_pct",
    "max_total_exposure_pct",
    "stop_loss_pct",
    "take_profit_pct",
    "max_drawdown_pct",
    "max_daily_loss_pct",
    "max_open_orders",
    "max_orders_per_minute",
    "order_cooldown_seconds",
    "max_price_deviation_pct",
    "emergency_stop",
)

# Extra seconds to wait after a candle closes before polling it.
BAR_CLOSE_BUFFER_SECONDS = 3
# A last closed candle older than this many bar durations is considered stale.
MAX_STALE_BARS = 3
# Local position changes are given this long to show up on the exchange before
# a background reconcile may overwrite them.
POSITION_RECONCILE_GRACE_SECONDS = 15.0
ENGINE_STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "engine_state.json"


class TradingEngine:
    def __init__(self, exchange_id: str, strategy: BaseStrategy,
                 symbol: str = TradingConstants.DEFAULT_SYMBOL, timeframe: str = "1h",
                 market_type: MarketType = MarketType.SPOT,
                 dry_run: bool = True,
                 config_id: Optional[str] = None):
        self.config_id = config_id
        self.sandbox = False
        self.leverage = 1
        self.margin_mode = "cross"
        self.position_mode = "net"
        self.default_order_type = "market"
        if config_id:
            cfg = get_exchange_config(config_id)
            if not cfg:
                raise ValueError(f"Exchange config '{config_id}' not found")
            exchange_id = cfg.get("exchange_id") or exchange_id
            market_type = market_type_from_config(cfg)
            self.sandbox = cfg.get("sandbox") is True
            self.leverage = max(1, int(cfg.get("leverage") or 1))
            self.margin_mode = cfg.get("margin_mode") or "cross"
            self.position_mode = cfg.get("position_mode") or "net"
            self.default_order_type = cfg.get("default_order_type") or "market"

        self.exchange_id = exchange_id
        self.strategy = strategy
        self.symbol = normalize_symbol(symbol, market_type)
        self.timeframe = timeframe
        self.market_type = market_type
        self.dry_run = dry_run

        strategy.set_param("symbol", self.symbol)
        strategy.set_param("timeframe", timeframe)

        effective_leverage = (
            self.leverage
            if market_type in (MarketType.SWAP, MarketType.FUTURE)
            else 1
        )
        self.event_bus = EventBus()
        self.storage = DataStorage()
        self.data_manager = DataManager(self.storage)
        risk_config = {
            key: settings.risk[key]
            for key in RISK_CONFIG_KEYS
            if key in (settings.risk or {})
        }
        risk_config["leverage"] = effective_leverage
        self.risk_manager = RiskManager(risk_config)
        self.notifier = Notifier()

        self.order_manager = OrderManager(
            exchange_id=exchange_id,
            risk_manager=self.risk_manager,
            storage=self.storage,
            dry_run=dry_run,
            market_type=market_type,
            config_id=config_id,
            sandbox=self.sandbox,
            leverage=effective_leverage,
            margin_mode=self.margin_mode if effective_leverage > 1 or market_type in (MarketType.SWAP, MarketType.FUTURE) else "cross",
            position_mode=self.position_mode,
        )

        self.portfolio_tracker = PortfolioTracker(
            exchange_id, market_type, config_id=config_id
        )

        self._trading_settings_applied = False
        self._lock = threading.RLock()

        self._running = False
        self._stopped = False
        self._scheduler = BackgroundScheduler()
        self._position_side = None
        self._position_size = 0.0
        self._entry_price = 0.0
        self._entry_fee = 0.0
        self._entry_order_id = None
        self._opened_at = None
        self._position_synced = False
        self._last_position_change_at = None
        self._last_bar_time = None
        self._order_pnl_totals: dict = {}
        self._order_fee_totals: dict = {}
        self._last_error = None
        self._latest_price = 0.0
        self._last_signal = "hold"
        self._last_tick_at = None
        self._reconcile_done = False
        self._state_path = ENGINE_STATE_FILE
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
        self._apply_exchange_trading_settings()
        if not self.dry_run:
            # Refresh the real account equity before the first snapshot so the
            # dashboard baseline never comes from the backtest default capital.
            self._update_portfolio()
            self._reconcile_with_exchange()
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
        # Tick is scheduled one-shot at each bar close so signals are always
        # evaluated on a closed candle aligned to the exchange clock.
        self._schedule_next_tick()
        self._scheduler.add_job(
            self._update_portfolio,
            "interval",
            minutes=1,
            id="portfolio_update",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=30,
        )
        self._scheduler.add_job(
            self._persist_state,
            "interval",
            minutes=1,
            id="state_persist",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=30,
        )
        self._scheduler.add_job(
            self._poll_orders,
            "interval",
            seconds=5,
            id="order_poll",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=15,
        )
        self._scheduler.start()

        logger.info(
            f"Scheduler started, timeframe: {self.timeframe} "
            f"({self._timeframe_to_minutes()} min bars)"
        )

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
            self._persist_state()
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

    def _apply_exchange_trading_settings(self) -> None:
        """Apply configured leverage/margin/position mode to the exchange."""
        if self._trading_settings_applied or self.dry_run:
            return
        self._trading_settings_applied = True
        if self.market_type not in (MarketType.SWAP, MarketType.FUTURE):
            return
        try:
            connector = self.order_manager.connector
            hedge = self.position_mode == "hedge"
            connector.set_position_mode(hedge, self.symbol)
            connector.set_leverage(
                self.symbol, self.leverage, margin_mode=self.margin_mode,
            )
            logger.info(
                f"Applied trading settings: leverage={self.leverage}x "
                f"margin_mode={self.margin_mode} position_mode={self.position_mode}"
            )
        except Exception as e:
            logger.warning(f"Failed to apply exchange trading settings: {e}")

    def _sync_position_from_exchange(self, force: bool = False) -> None:
        """Load or reconcile the exchange position.

        On startup the position is adopted once. During live ticks the method
        re-checks the exchange (when no local orders are pending and the last
        local position change is older than a short grace period) so that an
        exchange-side stop-loss/take-profit fill or a manual close is
        reflected in the engine instead of trading on a stale position.
        """
        if self.dry_run:
            return
        if self._position_synced:
            if not force:
                return
            if self.order_manager.has_pending_orders():
                return
            if self._position_change_recent():
                return
        try:
            snapshot = self.portfolio_tracker.update()
            if getattr(snapshot, "is_stale", False):
                # PortfolioTracker swallows transport errors and returns the
                # last known equity; treating that as "no position" would
                # wrongly clear a live position. Retry next tick instead.
                logger.warning("Portfolio snapshot is stale; skipping position sync")
                return
            position = next(
                (p for p in snapshot.positions if p.symbol == self.symbol and p.size > 0),
                None,
            )
            if not position:
                if self.market_type in (MarketType.SWAP, MarketType.FUTURE) and self._position_side:
                    logger.info(
                        f"Exchange reports no open position for {self.symbol}; "
                        "clearing local position state"
                    )
                    self._clear_position_state()
                self.risk_manager.update_equity(snapshot.total_equity)
                self._ensure_initial_equity(snapshot.total_equity)
                self._position_synced = True
                return
            self._position_side = position.side or None
            self._position_size = float(position.size)
            self._entry_price = float(position.entry_price)
            self._entry_order_id = getattr(position, "order_id", None) or self._entry_order_id
            self._opened_at = getattr(position, "opened_at", None) or self._opened_at
            if not self._entry_order_id:
                self._resolve_entry_metadata_from_trades()
            if not self._entry_order_id:
                try:
                    persisted = self.storage.get_position_snapshots(self.config_id)
                    previous = next(
                        (p for p in persisted if p.get("symbol") == self.symbol),
                        None,
                    )
                    if previous:
                        self._entry_order_id = previous.get("order_id")
                        self._opened_at = previous.get("opened_at") or self._opened_at
                except Exception as e:
                    logger.warning(f"Failed to load persisted position metadata: {e}")
            self.risk_manager.update_equity(snapshot.total_equity)
            self._ensure_initial_equity(snapshot.total_equity)
            self.strategy.state.position_side = self._position_side
            self.strategy.state.position_size = self._position_size
            self.strategy.state.entry_price = self._entry_price
            self._position_synced = True
            logger.info(
                f"Synced existing position from exchange: {self.symbol} "
                f"{self._position_side} size={self._position_size:.8f} "
                f"entry={self._entry_price:.2f}"
            )
        except Exception as e:
            # Leave _position_synced False so the next tick retries.
            logger.warning(f"Failed to sync position from exchange: {e}")

    def _position_change_recent(self) -> bool:
        if self._last_position_change_at is None:
            return False
        elapsed = (datetime.now() - self._last_position_change_at).total_seconds()
        return elapsed < POSITION_RECONCILE_GRACE_SECONDS

    def _clear_position_state(self) -> None:
        self._position_side = None
        self._position_size = 0.0
        self._entry_price = 0.0
        self._entry_fee = 0.0
        self._entry_order_id = None
        self._opened_at = None
        self._last_position_change_at = datetime.now()
        self.strategy.state.position_side = None
        self.strategy.state.position_size = 0.0
        self.strategy.state.entry_price = 0.0

    def _resolve_entry_metadata_from_trades(self) -> None:
        """Backfill the opening order id/time from persisted trade history.

        Pick the earliest buy after the last sell, which is the order that
        opened the currently open position cycle.
        """
        if self._entry_order_id and self._opened_at:
            return
        try:
            history = self.storage.get_trade_history(limit=200, offset=0)
        except Exception as e:
            logger.debug(f"Failed to load trade history for position metadata: {e}")
            return
        symbol_trades = [
            t for t in reversed(history.get("trades", []))
            if t.get("symbol") == self.symbol
            and (
                not self.config_id
                or t.get("config_id") in (None, "", self.config_id)
            )
        ]
        last_sell_index = -1
        for index, trade in enumerate(symbol_trades):
            if str(trade.get("side") or "").lower() == "sell":
                last_sell_index = index
        for trade in symbol_trades[last_sell_index + 1:]:
            if str(trade.get("side") or "").lower() != "buy":
                continue
            self._entry_order_id = self._entry_order_id or trade.get("id")
            self._opened_at = self._opened_at or trade.get("time")
            return

    def _on_tick(self) -> Optional[dict]:
        with self._lock:
            if not self._running:
                return None
            try:
                self._process_pending_orders()
                self._sync_position_from_exchange(force=True)
                data = self.data_manager.get_latest_candles(
                    self.exchange_id, self.symbol, self.timeframe,
                    limit=200, market_type=self.market_type,
                    config_id=self.config_id,
                    allow_stale_fallback=False,
                )

                if data.empty:
                    self._last_error = "无法获取行情数据，请检查交易对与网络连接"
                    logger.warning("No data available")
                    return None

                data = self._closed_candles(data)
                if data.empty:
                    self._last_error = "行情数据不足或尚未收盘"
                    return None
                if self._candles_stale(data):
                    self._last_error = (
                        f"行情数据已过期（最后K线 {data.index[-1]}），已暂停交易"
                    )
                    logger.warning(self._last_error)
                    return None

                last_bar = data.index[-1]
                if self._last_bar_time is not None and last_bar <= self._last_bar_time:
                    # Same closed candle already processed: no new signal.
                    self._last_tick_at = datetime.now().isoformat()
                    return {
                        "signal": "hold",
                        "price": float(data["close"].iloc[-1]),
                        "position": self._position_side,
                        "timestamp": str(datetime.now()),
                        "skipped": "no_new_bar",
                    }

                self.strategy.on_bar(data)

                self.event_bus.publish(Event(EventType.TICK, {
                    "symbol": self.symbol,
                    "price": data["close"].iloc[-1],
                    "timestamp": str(last_bar),
                }))

                signal = self.strategy.on_tick(data)

                price = float(data["close"].iloc[-1])
                self._latest_price = price
                self.risk_manager.reference_price = price
                self._last_signal = signal.signal_type.value if signal else "hold"
                self._last_tick_at = datetime.now().isoformat()
                self._last_bar_time = last_bar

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

    def _process_pending_orders(self) -> None:
        """Reconcile uncertain submissions and apply incremental order fills."""
        self.order_manager.reconcile_uncertain_orders()
        updates = self.order_manager.refresh_tracked_orders()
        for tracked, order, delta_base, fee_delta in updates:
            self._apply_tracked_fill(
                order, tracked.signal, tracked.risk_check, delta_base,
                fee_override=fee_delta,
            )

    def _poll_orders(self) -> None:
        """Poll tracked exchange orders between bar closes.

        Limit orders can fill minutes after submission; waiting for the next
        bar close would leave position state stale for up to a full timeframe.
        """
        if self.dry_run or not self._running:
            return
        if not self.order_manager.has_pending_orders():
            return
        with self._lock:
            try:
                self._process_pending_orders()
            except Exception as e:
                logger.warning(f"Order poll error: {e}")

    def _apply_tracked_fill(self, order, signal, risk_check, base_amount: float,
                            fee_override: Optional[float] = None) -> None:
        """Apply an incremental fill of a previously submitted order."""
        if base_amount <= 0:
            return
        contracts = float(order.amount) if order.amount else None
        fee = fee_override if fee_override is not None else float(getattr(order, "fee", 0) or 0)
        trade = ExecutedTrade(
            order=order, signal=signal, risk_check=risk_check,
            base_amount=base_amount, contracts=contracts, fee=fee,
        )
        self._trade_history_append(trade)
        if order.side == OrderSide.BUY:
            self._apply_buy_fill(order, trade, base_amount)
        else:
            self._apply_sell_fill(order, trade, base_amount)
        self._record_position_snapshot(self._latest_price or float(order.price or 0))

    def _trade_history_append(self, trade: ExecutedTrade) -> None:
        try:
            self.order_manager._trade_history.append(trade)
        except Exception:
            pass

    def _closed_candles(self, data):
        """Drop the still-forming candle and enforce freshness."""
        if data.empty:
            return data
        timeframe_ms = self._timeframe_to_minutes() * 60 * 1000
        now_ms = int(time.time() * 1000)
        last_ms = self._index_epoch_ms(data.index[-1])
        if last_ms is not None and now_ms < last_ms + timeframe_ms:
            # The latest candle has not closed yet.
            data = data.iloc[:-1]
        return data

    def _candles_stale(self, data) -> bool:
        if data.empty:
            return True
        last_ms = self._index_epoch_ms(data.index[-1])
        if last_ms is None:
            return True
        timeframe_ms = self._timeframe_to_minutes() * 60 * 1000
        now_ms = int(time.time() * 1000)
        return now_ms - last_ms > MAX_STALE_BARS * timeframe_ms

    @staticmethod
    def _index_epoch_ms(ts) -> Optional[int]:
        """Convert a candle index timestamp to epoch milliseconds.

        ``pandas.Timestamp.timestamp()`` treats naive timestamps as UTC, which
        shifts local exchange times by the UTC offset. Convert to a plain
        datetime first so naive values are interpreted in local time.
        """
        try:
            if hasattr(ts, "to_pydatetime"):
                ts = ts.to_pydatetime()
            return int(ts.timestamp() * 1000)
        except Exception:
            return None

    def _schedule_next_tick(self) -> None:
        """Schedule the next tick shortly after the next candle close."""
        now = datetime.now()
        minutes = self._timeframe_to_minutes()
        period_ms = minutes * 60 * 1000
        now_ms = int(now.timestamp() * 1000)
        next_close_ms = ((now_ms // period_ms) + 1) * period_ms
        run_at = datetime.fromtimestamp(
            (next_close_ms + BAR_CLOSE_BUFFER_SECONDS * 1000) / 1000
        )
        try:
            self._scheduler.add_job(
                self._tick_and_reschedule,
                "date",
                run_date=run_at,
                id="trading_tick",
                replace_existing=True,
                max_instances=1,
                coalesce=True,
                misfire_grace_time=max(minutes * 60, 60),
            )
        except Exception as e:
            logger.warning(f"Failed to schedule next tick: {e}")

    def _tick_and_reschedule(self) -> None:
        try:
            self._on_tick()
        finally:
            if self._running:
                self._schedule_next_tick()

    def _persist_state(self) -> None:
        try:
            state = {
                "strategy": self.strategy.name,
                "symbol": self.symbol,
                "exchange": self.exchange_id,
                "timeframe": self.timeframe,
                "position_side": self._position_side,
                "position_size": self._position_size,
                "entry_price": self._entry_price,
                "entry_order_id": self._entry_order_id,
                "opened_at": self._opened_at,
                "last_bar_time": str(self._last_bar_time) if self._last_bar_time else None,
                "last_price": self._latest_price,
                "last_signal": self._last_signal,
                "timestamp": str(datetime.now()),
            }
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._state_path, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"Failed to persist engine state: {e}")

    def _load_persisted_state(self) -> Optional[dict]:
        try:
            if not self._state_path.exists():
                return None
            with open(self._state_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load engine state: {e}")
            return None

    def _reconcile_with_exchange(self) -> None:
        """Startup reconciliation: adopt exchange position and open orders."""
        if self.dry_run or self._reconcile_done:
            return
        self._reconcile_done = True
        persisted = self._load_persisted_state()
        if persisted and persisted.get("symbol") == self.symbol:
            raw_last_bar_time = persisted.get("last_bar_time")
            if raw_last_bar_time:
                try:
                    self._last_bar_time = pd.Timestamp(raw_last_bar_time)
                except (TypeError, ValueError) as e:
                    logger.warning(
                        f"Ignoring invalid persisted last_bar_time "
                        f"{raw_last_bar_time!r}: {e}"
                    )
        try:
            self.order_manager.sync_open_orders(self.symbol)
            logger.info(
                f"Reconciled with exchange: {len(self.order_manager.get_open_orders())} "
                f"open order(s) tracked"
            )
        except Exception as e:
            logger.warning(f"Open order reconciliation failed: {e}")
        self._sync_position_from_exchange(force=True)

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
        with self._lock:
            self._update_portfolio_locked()

    def _update_portfolio_locked(self):
        try:
            if self.dry_run:
                self._current_equity()
                self._record_position_snapshot(self._latest_price or self._entry_price)
                self._persist_equity_snapshot()
                return
            snapshot = self.portfolio_tracker.update()
            if getattr(snapshot, "is_stale", False):
                logger.warning("Portfolio snapshot is stale; skipping portfolio update")
                return
            self.risk_manager.update_equity(snapshot.total_equity)
            position_value = sum(p.size * p.mark_price for p in snapshot.positions)
            self.risk_manager.update_exposure(
                position_value / max(1, self.risk_manager.leverage)
            )
            self._last_equity = float(snapshot.total_equity or 0)
            self._last_available_balance = float(snapshot.available_balance or 0)
            self._last_unrealized_pnl = float(snapshot.unrealized_pnl or 0)
            self._last_position_value = float(position_value or 0)
            self._ensure_initial_equity(self._last_equity)
            if self._initial_equity_known:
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
                    "order_id": (
                        getattr(p, "order_id", None)
                        or (self._entry_order_id if p.symbol == self.symbol else None)
                    ),
                    "opened_at": (
                        getattr(p, "opened_at", None)
                        or (self._opened_at if p.symbol == self.symbol else None)
                    ),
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
        if not self.dry_run and not self._initial_equity_known:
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
                    "leverage": self.leverage,
                    "order_id": self._entry_order_id,
                    "opened_at": self._opened_at,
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
        if self.order_manager.has_pending_orders():
            return False
        if signal.signal_type == SignalType.BUY:
            return self._position_side != "long"
        if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG):
            return self._position_side == "long"
        if signal.signal_type == SignalType.CLOSE_SHORT:
            return self._position_side == "short"
        return False

    def _apply_close_amount(self, signal: Signal) -> None:
        """Fill in the position size for close signals that omit an amount."""
        is_close = signal.signal_type in (
            SignalType.SELL, SignalType.CLOSE_LONG, SignalType.CLOSE_SHORT,
        )
        if is_close:
            signal.reduce_only = True
            if signal.position_side is None:
                if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG):
                    signal.position_side = "long"
                elif signal.signal_type == SignalType.CLOSE_SHORT:
                    signal.position_side = "short"
        if signal.amount is not None and float(signal.amount) > 0:
            return
        if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG):
            if self._position_side == "long" and self._position_size > 0:
                signal.amount = float(self._position_size)
        elif signal.signal_type == SignalType.CLOSE_SHORT:
            if self._position_side == "short" and self._position_size > 0:
                signal.amount = float(self._position_size)

    def set_emergency_stop(self, active: bool) -> None:
        """Block new entries without stopping the engine loop."""
        with self._lock:
            self.risk_manager.set_emergency_stop(active)

    def emergency_stop(self) -> None:
        """Stop the engine and cancel open orders."""
        self.set_emergency_stop(True)
        self.stop()

    def _execute_signal(self, signal: Signal) -> None:
        with self._lock:
            self._execute_signal_locked(signal)

    def _execute_signal_locked(self, signal: Signal) -> None:
        self._apply_close_amount(signal)
        if self.default_order_type == "limit" and signal.order_type.name == "MARKET":
            from exchange.base import OrderType
            signal.order_type = OrderType.LIMIT
        equity = self.portfolio_tracker.get_total_equity()
        if equity <= 0:
            self._update_portfolio()
            equity = self.portfolio_tracker.get_total_equity()
        if equity <= 0:
            equity = settings.backtest.get("initial_capital", 10000)

        if signal.order_type.name == "LIMIT" and not signal.price:
            signal.price = self._latest_price or signal.price
        risk_result = self.risk_manager.check_signal(signal, equity)
        if not risk_result.approved:
            logger.warning(f"Signal rejected by risk manager: {risk_result.reason}")
            self.event_bus.publish(Event(EventType.ERROR, {
                "error": f"Risk rejected: {risk_result.reason}",
                "signal": signal.signal_type.value,
                "symbol": signal.symbol,
            }))
            return

        if risk_result.suggested_stop_loss is not None:
            signal.stop_loss = risk_result.suggested_stop_loss
        if risk_result.suggested_take_profit is not None:
            signal.take_profit = risk_result.suggested_take_profit

        order_result = self.order_manager.execute_signal(
            signal, equity, risk_check=risk_result
        )

        if order_result.success and order_result.trade:
            self.risk_manager.record_order()
            order = order_result.order
            self._last_position_change_at = datetime.now()
            filled_amount = float(getattr(order_result.trade, "base_amount", 0) or 0)
            if order.status == OrderStatus.FILLED or filled_amount > 0:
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
        base_amount = float(getattr(trade, "base_amount", 0) or 0)
        if base_amount <= 0:
            base_amount = float(trade.signal.amount or trade.order.amount)
        if trade.order.side == OrderSide.BUY:
            self._apply_buy_fill(trade.order, trade, base_amount)
        else:
            self._apply_sell_fill(trade.order, trade, base_amount)

    def _apply_buy_fill(self, order, trade, base_amount: float) -> None:
        signal = getattr(trade, "signal", None)
        if signal is not None and (
            signal.signal_type == SignalType.CLOSE_SHORT
            or (signal.reduce_only and signal.position_side == "short")
        ):
            self._apply_short_close(order, trade, base_amount)
            return
        trade_price = float(order.price or trade.signal.price or 0)
        trade_fee = float(getattr(trade, "fee", 0) or getattr(order, "fee", 0) or 0)
        if self._position_side != "long":
            self._position_side = "long"
            self._position_size = 0.0
            self._entry_price = trade_price
            self._entry_fee = trade_fee
            self._entry_order_id = order.id
            self._opened_at = (
                trade.timestamp.isoformat()
                if getattr(trade, "timestamp", None)
                else datetime.now().isoformat()
            )
        elif self._entry_price == 0:
            self._entry_price = trade_price
        if not self._entry_order_id:
            self._entry_order_id = order.id
        if not self._opened_at:
            self._opened_at = (
                trade.timestamp.isoformat()
                if getattr(trade, "timestamp", None)
                else datetime.now().isoformat()
            )
        self._position_size += base_amount
        self._last_position_change_at = datetime.now()
        self.strategy.state.position_side = "long"
        self.strategy.state.position_size = self._position_size
        self.strategy.state.entry_price = self._entry_price

    def _apply_sell_fill(self, order, trade, base_amount: float) -> None:
        if self._position_side != "long":
            return
        trade_price = float(order.price or trade.signal.price or 0)
        trade_fee = float(getattr(trade, "fee", 0) or getattr(order, "fee", 0) or 0)
        close_amount = base_amount or self._position_size
        gross_pnl = float((trade_price - self._entry_price) * close_amount)
        entry_fee_share = (
            self._entry_fee * (close_amount / self._position_size)
            if self._position_size > 0 else 0.0
        )
        total_fee = entry_fee_share + trade_fee
        pnl = gross_pnl - total_fee
        cost_basis = self._entry_price * close_amount + entry_fee_share
        pnl_pct = (pnl / cost_basis * 100) if cost_basis > 0 else 0.0
        self.risk_manager.update_pnl(pnl)
        self._realized_pnl += pnl
        cumulative = self._order_pnl_totals.get(order.id, 0.0) + pnl
        cumulative_fee = self._order_fee_totals.get(order.id, 0.0) + total_fee
        self._order_pnl_totals[order.id] = cumulative
        self._order_fee_totals[order.id] = cumulative_fee
        self.storage.update_trade_pnl(
            order.id, cumulative, pnl_pct, fee=cumulative_fee,
        )
        self._position_size = max(self._position_size - close_amount, 0.0)
        if self._position_size <= 1e-12:
            self._position_side = None
            self._position_size = 0.0
            self._entry_price = 0.0
            self._entry_fee = 0.0
            self._entry_order_id = None
            self._opened_at = None
        else:
            self._entry_fee = max(0.0, self._entry_fee - entry_fee_share)
        self._last_position_change_at = datetime.now()
        self.strategy.state.position_side = self._position_side
        self.strategy.state.position_size = self._position_size
        self.strategy.state.entry_price = self._entry_price

    def _apply_short_close(self, order, trade, base_amount: float) -> None:
        if self._position_side != "short":
            return
        trade_price = float(order.price or trade.signal.price or 0)
        trade_fee = float(getattr(trade, "fee", 0) or getattr(order, "fee", 0) or 0)
        close_amount = min(float(base_amount or self._position_size), self._position_size)
        if close_amount <= 0:
            return
        gross_pnl = float((self._entry_price - trade_price) * close_amount)
        entry_fee_share = (
            self._entry_fee * (close_amount / self._position_size)
            if self._position_size > 0 else 0.0
        )
        total_fee = entry_fee_share + trade_fee
        pnl = gross_pnl - total_fee
        cost_basis = self._entry_price * close_amount + entry_fee_share
        pnl_pct = (pnl / cost_basis * 100) if cost_basis > 0 else 0.0
        self.risk_manager.update_pnl(pnl)
        self._realized_pnl += pnl
        cumulative = self._order_pnl_totals.get(order.id, 0.0) + pnl
        cumulative_fee = self._order_fee_totals.get(order.id, 0.0) + total_fee
        self._order_pnl_totals[order.id] = cumulative
        self._order_fee_totals[order.id] = cumulative_fee
        self.storage.update_trade_pnl(
            order.id, cumulative, pnl_pct, fee=cumulative_fee,
        )
        self._position_size = max(self._position_size - close_amount, 0.0)
        if self._position_size <= 1e-12:
            self._position_side = None
            self._position_size = 0.0
            self._entry_price = 0.0
            self._entry_fee = 0.0
            self._entry_order_id = None
            self._opened_at = None
        else:
            self._entry_fee = max(0.0, self._entry_fee - entry_fee_share)
        self._last_position_change_at = datetime.now()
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
            "leverage": (
                self.leverage
                if self.market_type in (MarketType.SWAP, MarketType.FUTURE)
                else 1
            ),
            "margin_mode": self.margin_mode,
            "position_mode": self.position_mode,
            "default_order_type": self.default_order_type,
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
                "leverage": self.leverage,
                "order_id": self._entry_order_id,
                "opened_at": self._opened_at,
            },
            "last_price": self._latest_price,
            "last_signal": self._last_signal,
            "last_tick_at": self._last_tick_at,
            "open_orders": len(self.order_manager.get_open_orders()),
            "trade_history_count": len(self.order_manager.get_trade_history()),
            "error": self._last_error,
        }

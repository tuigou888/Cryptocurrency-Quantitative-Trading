from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional, Dict, Any, Deque
from collections import deque

from strategy.base import Signal, SignalType
from utils.logger import logger
from utils.validators import validate_positive, validate_non_negative
from utils.structured_logging import structured_logger
from config.constants import RiskConstants
from risk.checks import check_stop_loss as _check_stop_loss, check_take_profit as _check_take_profit


@dataclass
class RiskCheckResult:
    approved: bool
    risk_level: str = "low"
    adjusted_amount: Optional[float] = None
    suggested_stop_loss: Optional[float] = None
    suggested_take_profit: Optional[float] = None
    risk_message: Optional[str] = None
    reason: Optional[str] = None


class RiskManager:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        if config is None:
            config = {}
        self.max_position_size_pct = config.get("max_position_size_pct", RiskConstants.DEFAULT_MAX_POSITION_SIZE_PCT)
        self.max_total_exposure_pct = config.get("max_total_exposure_pct", RiskConstants.DEFAULT_MAX_TOTAL_EXPOSURE_PCT)
        self.stop_loss_pct = config.get("stop_loss_pct", RiskConstants.DEFAULT_STOP_LOSS_PCT)
        self.take_profit_pct = config.get("take_profit_pct", RiskConstants.DEFAULT_TAKE_PROFIT_PCT)
        self.max_drawdown_pct = config.get("max_drawdown_pct", RiskConstants.DEFAULT_MAX_DRAWDOWN_PCT)
        self.max_daily_loss_pct = config.get("max_daily_loss_pct", RiskConstants.DEFAULT_MAX_DAILY_LOSS_PCT)
        self.max_open_orders = config.get("max_open_orders", RiskConstants.DEFAULT_MAX_OPEN_ORDERS)
        self.leverage = max(1, int(config.get("leverage") or 1))
        # Execution-frequency guards for automated trading. Defaults keep the
        # legacy behavior (no throttling) unless configured.
        self.max_orders_per_minute = int(config.get("max_orders_per_minute") or 0)
        self.order_cooldown_seconds = float(config.get("order_cooldown_seconds") or 0.0)
        self.max_price_deviation_pct = float(config.get("max_price_deviation_pct") or 0.0)
        self.emergency_stop = bool(config.get("emergency_stop", False))

        self._current_equity = 0.0
        self._peak_equity = 0.0
        self._daily_pnl = 0.0
        self._daily_start_equity = 0.0
        self._daily_reset_time = datetime.now()
        self._open_orders = 0
        self._open_orders_count = 0
        self._total_exposure = 0.0
        self._order_timestamps: Deque[datetime] = deque()
        self._last_order_at: Optional[datetime] = None
        self.reference_price: float = 0.0

    def update_equity(self, equity: float) -> None:
        self._current_equity = equity
        if equity > self._peak_equity:
            self._peak_equity = equity

        now = datetime.now()
        if now.date() != self._daily_reset_time.date():
            self._daily_pnl = 0.0
            self._daily_start_equity = equity
            self._daily_reset_time = now
        elif self._daily_start_equity <= 0 and equity > 0:
            self._daily_start_equity = equity

    def update_pnl(self, pnl: float) -> None:
        self._daily_pnl += pnl

    def update_open_orders(self, count: int) -> None:
        self._open_orders_count = count

    def update_exposure(self, exposure: float) -> None:
        self._total_exposure = exposure

    def _pre_signal_check(self, signal: Signal) -> Optional[RiskCheckResult]:
        """Hook for subclasses to add risk checks before equity is updated."""
        return None

    def _on_risk_rejection(self, reason: str) -> None:
        """Hook for subclasses to react to critical risk rejections."""

    def _on_signal_approved(self, signal: Signal) -> None:
        """Hook for subclasses to react to approved signals."""

    def _max_position_fraction(self, signal: Signal) -> float:
        """Maximum fraction of equity used for one entry signal."""
        return self.max_position_size_pct

    def check_signal(self, signal: Signal, equity: float) -> RiskCheckResult:
        if signal.signal_type == SignalType.HOLD:
            return RiskCheckResult(approved=True, reason="Hold signal, no action needed")

        pre_check = self._pre_signal_check(signal)
        if pre_check is not None:
            return pre_check

        self.update_equity(equity)

        # Closing an existing position must never be blocked by entry-side
        # risk limits (daily loss / drawdown / exposure / emergency stop).
        if signal.signal_type in (SignalType.SELL, SignalType.CLOSE_LONG, SignalType.CLOSE_SHORT):
            return RiskCheckResult(
                approved=True,
                reason="Closing position approved",
                adjusted_amount=signal.amount,
                risk_level="low",
            )

        if self.emergency_stop:
            structured_logger.audit(
                action="risk_rejected",
                entity="signal",
                entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                details={
                    "reason": "emergency_stop",
                    "signal_type": signal.signal_type.value,
                    "symbol": signal.symbol,
                },
            )
            return RiskCheckResult(
                approved=False,
                reason="Emergency stop is active: new orders are blocked",
                risk_level="critical",
            )

        if equity <= 0:
            structured_logger.audit(
                action="risk_rejected",
                entity="signal",
                entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                details={
                    "reason": "No equity available",
                    "signal_type": signal.signal_type.value,
                    "symbol": signal.symbol,
                    "equity": equity,
                },
            )
            self._on_risk_rejection("no_equity")
            return RiskCheckResult(approved=False, reason="No equity available", risk_level="critical")

        daily_loss_limit = self._daily_start_equity * self.max_daily_loss_pct
        if self._daily_pnl < -daily_loss_limit:
            structured_logger.audit(
                action="risk_rejected",
                entity="signal",
                entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                details={
                    "reason": "daily_loss_limit",
                    "daily_pnl": self._daily_pnl,
                    "limit": -daily_loss_limit,
                    "signal_type": signal.signal_type.value,
                    "symbol": signal.symbol,
                },
            )
            self._on_risk_rejection("daily_loss_limit")
            return RiskCheckResult(
                approved=False,
                reason=f"Daily loss limit reached: {self._daily_pnl:.2f} < -{daily_loss_limit:.2f}",
                risk_level="critical",
            )

        if self._peak_equity > 0:
            drawdown = (self._peak_equity - self._current_equity) / self._peak_equity
            if drawdown > self.max_drawdown_pct:
                structured_logger.audit(
                    action="risk_rejected",
                    entity="signal",
                    entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                    details={
                        "reason": "max_drawdown",
                        "drawdown": drawdown,
                        "limit": self.max_drawdown_pct,
                        "signal_type": signal.signal_type.value,
                        "symbol": signal.symbol,
                    },
                )
                self._on_risk_rejection("max_drawdown")
                return RiskCheckResult(
                    approved=False,
                    reason=f"Max drawdown exceeded: {drawdown:.2%} > {self.max_drawdown_pct:.2%}",
                    risk_level="critical",
                )

        if self._open_orders_count >= self.max_open_orders:
            structured_logger.audit(
                action="risk_rejected",
                entity="signal",
                entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                details={
                    "reason": "max_open_orders",
                    "current": self._open_orders_count,
                    "limit": self.max_open_orders,
                    "signal_type": signal.signal_type.value,
                    "symbol": signal.symbol,
                },
            )
            return RiskCheckResult(
                approved=False,
                reason=f"Max open orders reached: {self._open_orders_count}/{self.max_open_orders}",
                risk_level="high",
            )

        frequency_rejection = self._check_order_frequency(signal)
        if frequency_rejection is not None:
            return frequency_rejection

        if signal.signal_type == SignalType.BUY:
            signal.price = float(signal.price)
            if signal.price <= 0:
                return RiskCheckResult(
                    approved=False,
                    reason="Invalid signal price",
                    risk_level="high",
                )

            max_fraction = self._max_position_fraction(signal)
            if signal.amount is None or signal.amount <= 0:
                # Margin-based sizing: equity * position_pct * leverage buys
                # that much notional exposure, matching the configured leverage.
                notional = equity * max_fraction * self.leverage
                signal.amount = float(notional / signal.price)
                logger.info(
                    f"Position size calculated: {signal.amount:.6f} "
                    f"({max_fraction:.0%} of equity, {self.leverage}x leverage)"
                )
            else:
                signal.amount = float(signal.amount)
                position_value = signal.amount * signal.price
                max_notional = equity * max_fraction * self.leverage
                if position_value > max_notional:
                    adjusted_amount = float(max_notional / signal.price)
                    logger.warning(
                        f"Position size adjusted: {signal.amount} -> {adjusted_amount:.6f} "
                        f"(max {max_fraction:.0%} of equity, {self.leverage}x leverage)"
                    )
                    signal.amount = adjusted_amount

            position_value = signal.amount * signal.price
            # Exposure limit is measured as margin occupied relative to
            # equity, so leverage scales the possible notional consistently.
            margin_used = position_value / self.leverage
            total_exposure_pct = (self._total_exposure + margin_used) / equity if equity > 0 else 1
            if total_exposure_pct > self.max_total_exposure_pct:
                structured_logger.audit(
                    action="risk_rejected",
                    entity="signal",
                    entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                    details={
                        "reason": "max_total_exposure",
                        "exposure_pct": total_exposure_pct,
                        "limit": self.max_total_exposure_pct,
                        "signal_type": signal.signal_type.value,
                        "symbol": signal.symbol,
                    },
                )
                return RiskCheckResult(
                    approved=False,
                    reason=f"Total exposure would exceed limit: {total_exposure_pct:.2%} > {self.max_total_exposure_pct:.2%}",
                    risk_level="high",
                )

        suggested_stop_loss = None
        suggested_take_profit = None
        if signal.stop_loss is None and signal.signal_type == SignalType.BUY:
            signal.stop_loss = float(signal.price) * (1 - self.stop_loss_pct)
            suggested_stop_loss = signal.stop_loss
        if signal.take_profit is None and signal.signal_type == SignalType.BUY:
            signal.take_profit = float(signal.price) * (1 + self.take_profit_pct)
            suggested_take_profit = signal.take_profit

        risk_level = "low"
        if self._daily_pnl < 0:
            risk_level = "medium"
        drawdown = (self._peak_equity - self._current_equity) / self._peak_equity if self._peak_equity > 0 else 0
        if drawdown > self.max_drawdown_pct * 0.5:
            risk_level = "high"

        self._on_signal_approved(signal)
        return RiskCheckResult(
            approved=True,
            reason="Signal approved",
            adjusted_amount=signal.amount,
            suggested_stop_loss=suggested_stop_loss,
            suggested_take_profit=suggested_take_profit,
            risk_level=risk_level,
        )

    def _check_order_frequency(self, signal: Signal) -> Optional[RiskCheckResult]:
        """Enforce per-minute order cap and cooldown between orders."""
        now = datetime.now()
        if self.max_orders_per_minute > 0:
            cutoff = now - timedelta(minutes=1)
            while self._order_timestamps and self._order_timestamps[0] < cutoff:
                self._order_timestamps.popleft()
            if len(self._order_timestamps) >= self.max_orders_per_minute:
                structured_logger.audit(
                    action="risk_rejected",
                    entity="signal",
                    entity_id=f"{signal.signal_type.value}_{signal.symbol}",
                    details={
                        "reason": "order_rate_limit",
                        "count": len(self._order_timestamps),
                        "limit": self.max_orders_per_minute,
                        "signal_type": signal.signal_type.value,
                        "symbol": signal.symbol,
                    },
                )
                return RiskCheckResult(
                    approved=False,
                    reason=(
                        f"Order rate limit reached: {len(self._order_timestamps)}"
                        f"/{self.max_orders_per_minute} per minute"
                    ),
                    risk_level="high",
                )
        if (
            self.order_cooldown_seconds > 0
            and self._last_order_at is not None
            and (now - self._last_order_at).total_seconds() < self.order_cooldown_seconds
        ):
            remaining = self.order_cooldown_seconds - (now - self._last_order_at).total_seconds()
            return RiskCheckResult(
                approved=False,
                reason=f"Order cooldown active: wait {remaining:.1f}s",
                risk_level="medium",
            )
        if (
            self.max_price_deviation_pct > 0
            and self.reference_price
            and signal.price
            and signal.price > 0
        ):
            deviation = abs(signal.price - self.reference_price) / self.reference_price
            if deviation > self.max_price_deviation_pct:
                return RiskCheckResult(
                    approved=False,
                    reason=(
                        f"Signal price deviates {deviation:.2%} from market reference "
                        f"(limit {self.max_price_deviation_pct:.2%})"
                    ),
                    risk_level="high",
                )
        return None

    def record_order(self, at: Optional[datetime] = None) -> None:
        """Record that an order was submitted (for frequency/cooldown limits)."""
        now = at or datetime.now()
        self._order_timestamps.append(now)
        self._last_order_at = now

    def set_emergency_stop(self, active: bool) -> None:
        self.emergency_stop = bool(active)
        logger.warning(f"Risk emergency stop {'enabled' if active else 'disabled'}")

    def check_stop_loss(self, entry_price: float, current_price: float, side: str) -> bool:
        return _check_stop_loss(entry_price, current_price, side, self.stop_loss_pct)

    def check_take_profit(self, entry_price: float, current_price: float, side: str) -> bool:
        return _check_take_profit(entry_price, current_price, side, self.take_profit_pct)

    def get_status(self) -> dict[str, Any]:
        return {
            "current_equity": self._current_equity,
            "peak_equity": self._peak_equity,
            "daily_pnl": self._daily_pnl,
            "open_orders": self._open_orders_count,
            "total_exposure": self._total_exposure,
            "drawdown": (self._peak_equity - self._current_equity) / self._peak_equity if self._peak_equity > 0 else 0,
            "emergency_stop": self.emergency_stop,
            "max_orders_per_minute": self.max_orders_per_minute,
            "order_cooldown_seconds": self.order_cooldown_seconds,
        }

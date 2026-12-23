import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from exchange.base import Order, OrderSide, OrderType, OrderStatus, MarketType
from exchange.ccxt_connector import ExchangeFactory
from exchange.errors import describe_exchange_error, OrderPlacementUncertain
from strategy.base import Signal, SignalType
from risk.manager import RiskManager, RiskCheckResult
from data.storage import DataStorage
from utils.logger import logger
from utils.structured_logging import structured_logger


TERMINAL_STATUSES = (
    OrderStatus.FILLED,
    OrderStatus.CANCELED,
    OrderStatus.REJECTED,
    OrderStatus.EXPIRED,
)


@dataclass
class TrackedOrder:
    """An exchange order that has not reached a terminal state yet."""
    order: Order
    signal: Signal
    risk_check: RiskCheckResult
    order_amount: float
    accounted_units: float = 0.0
    fee_reported: float = 0.0
    client_order_id: str = ""


def _to_float(value: Any, default: float = 0.0) -> float:
    """Best-effort float conversion for exchange/order fields."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class OrderResult:
    """Result of an order execution attempt."""
    success: bool
    order_id: Optional[str] = None
    error: Optional[str] = None
    order: Optional[Order] = None
    trade: Optional["ExecutedTrade"] = None

    @classmethod
    def success_result(cls, order: Order, trade: "ExecutedTrade") -> "OrderResult":
        return cls(
            success=True,
            order_id=order.id,
            order=order,
            trade=trade,
        )

    @classmethod
    def failure(cls, error: str) -> "OrderResult":
        return cls(success=False, error=error)


@dataclass
class ExecutedTrade:
    order: Order
    signal: Signal
    risk_check: RiskCheckResult
    base_amount: float = 0.0
    contracts: Optional[float] = None
    timestamp: datetime = field(default_factory=datetime.now)
    fee: float = 0.0


class OrderManager:
    def __init__(self, exchange_id: str, risk_manager: RiskManager,
                 storage: DataStorage = None, dry_run: bool = False,
                 market_type: MarketType = MarketType.SPOT,
                 config_id: Optional[str] = None,
                 sandbox: bool = False,
                 leverage: int = 1,
                 margin_mode: str = "cross",
                 position_mode: str = "net"):
        self.exchange_id = exchange_id
        self.risk_manager = risk_manager
        self.storage = storage
        self.dry_run = dry_run
        self.market_type = market_type
        self.config_id = config_id
        self.sandbox = sandbox
        self.leverage = max(1, int(leverage or 1))
        self.margin_mode = margin_mode if margin_mode in ("cross", "isolated") else "cross"
        self.position_mode = position_mode if position_mode in ("net", "hedge") else "net"

        self._open_orders: dict[str, Order] = {}
        self._tracked_orders: dict[str, TrackedOrder] = {}
        self._uncertain_orders: dict[str, dict] = {}
        self._trade_history = deque(maxlen=50000)
        self._connector = None

    @property
    def connector(self) -> Any:
        if self._connector is None:
            if self.config_id:
                self._connector = ExchangeFactory.create_from_config(self.config_id)
            else:
                self._connector = ExchangeFactory.create(self.exchange_id, self.market_type)
        return self._connector

    def _is_derivative(self) -> bool:
        return self.market_type in (MarketType.SWAP, MarketType.FUTURE)

    def _to_order_amount(self, symbol: str, base_amount: float) -> float:
        """Convert a base-currency amount to the exchange's order units.

        Spot orders use the base currency directly. Contract markets such as
        OKX/Binance swaps expect a number of contracts, so divide by the
        market's contractSize and respect its amount precision.
        """
        if not self._is_derivative():
            return base_amount
        try:
            exchange = self.connector.exchange
            exchange.load_markets()
            market = exchange.market(symbol)
            if not market:
                return base_amount
            contract_size = float(market.get("contractSize") or 1) or 1
            contracts = base_amount / contract_size
            try:
                return float(exchange.amount_to_precision(symbol, contracts))
            except Exception:
                precision = (market.get("precision") or {}).get("amount")
                if isinstance(precision, int):
                    return round(contracts, precision)
                if isinstance(precision, float) and precision > 0:
                    return math.floor(contracts / precision) * precision
                return contracts
        except Exception as e:
            logger.warning(f"Failed to convert amount to contracts for {symbol}: {e}")
            return base_amount

    def _to_base_amount(self, symbol: str, order_units: float) -> float:
        """Convert exchange order units (contracts) back to base currency."""
        if not self._is_derivative():
            return float(order_units)
        try:
            exchange = self.connector.exchange
            exchange.load_markets()
            market = exchange.market(symbol)
            if not market:
                return float(order_units)
            contract_size = float(market.get("contractSize") or 1) or 1
            return float(order_units) * contract_size
        except Exception as e:
            logger.warning(f"Failed to convert contracts to base amount for {symbol}: {e}")
            return float(order_units)

    def _execution_mode(self) -> str:
        if self.dry_run:
            return "dry_run"
        if self.sandbox:
            return "sandbox"
        return "live"

    def _estimated_fee_rate(self, order_side: OrderSide, order_type: OrderType) -> float:
        """Return the fee rate used when an exchange omits fee data."""
        is_maker = order_type == OrderType.LIMIT
        derivative = self._is_derivative()
        if is_maker:
            return 0.0003 if derivative else 0.0002
        return 0.0015 if derivative else 0.001

    def _persisted_status(self, order: Order) -> str:
        """Dry-run fills are immediate simulations, not exchange fills."""
        if self.dry_run and order.status == OrderStatus.FILLED:
            return "simulated"
        return order.status.value

    @staticmethod
    def _is_closing_signal(signal: Signal) -> bool:
        return signal.signal_type in (
            SignalType.SELL, SignalType.CLOSE_LONG, SignalType.CLOSE_SHORT,
        ) or bool(signal.reduce_only)

    def _sync_open_order_count(self) -> None:
        self.risk_manager.update_open_orders(len(self._open_orders))

    def _build_order_params(self, signal: Signal, order_side: OrderSide) -> dict:
        """Build exchange parameters for placement.

        * Hedge mode derives ``positionSide`` from the position being opened
          or closed, never simply from the order side (a SELL closing a long
          must send ``positionSide=long``).
        * Closing derivative orders carry ``reduceOnly`` so a stale size can
          never flip the position.
        * Exchange-side stop-loss/take-profit attachments are derivative-only;
          spot orders rely on engine-side risk controls.
        """
        params: dict = {}
        closing = self._is_closing_signal(signal)
        if self._is_derivative():
            params["marginMode"] = self.margin_mode
            if self.position_mode == "hedge":
                if closing:
                    position_side = signal.position_side
                    if position_side not in ("long", "short"):
                        # Closing a long is a SELL, closing a short is a BUY.
                        position_side = "long" if order_side == OrderSide.SELL else "short"
                else:
                    position_side = "long" if order_side == OrderSide.BUY else "short"
                # Hedge mode identifies the position being reduced via
                # positionSide; OKX does not accept reduceOnly in hedge mode.
                params["positionSide"] = position_side
            elif closing:
                params["reduceOnly"] = True

            if signal.stop_loss is not None:
                params["stopLoss"] = {"triggerPrice": float(signal.stop_loss)}
            if signal.take_profit is not None:
                params["takeProfit"] = {"triggerPrice": float(signal.take_profit)}
        return params

    def execute_signal(self, signal: Signal, equity: float,
                       risk_check: Optional[RiskCheckResult] = None) -> OrderResult:
        if signal.signal_type == SignalType.HOLD:
            return OrderResult.failure("Signal type is HOLD")

        if risk_check is None:
            risk_check = self.risk_manager.check_signal(signal, equity)
        if not risk_check.approved:
            logger.warning(f"Signal rejected by risk manager: {risk_check.reason}")
            return OrderResult.failure(f"Risk rejected: {risk_check.reason}")

        order_side = self._signal_to_order_side(signal)
        if order_side is None:
            return OrderResult.failure(f"Unknown signal type: {signal.signal_type}")

        amount = float(signal.amount or risk_check.adjusted_amount or 0)
        if amount <= 0:
            logger.warning("No valid amount for order")
            return OrderResult.failure("No valid amount for order")

        order_amount = float(self._to_order_amount(signal.symbol, amount))
        if order_amount <= 0:
            logger.warning(
                f"Order amount too small after contract conversion: "
                f"base={amount} contracts={order_amount}"
            )
            return OrderResult.failure("No valid amount for order")

        order_type = signal.order_type
        price = float(signal.price) if order_type == OrderType.LIMIT else None

        if self.dry_run:
            dry_fee = amount * float(signal.price) * self._estimated_fee_rate(order_side, order_type)
            order = Order(
                id=f"DRY_{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
                symbol=signal.symbol,
                side=order_side,
                order_type=order_type,
                price=float(signal.price),
                amount=order_amount,
                status=OrderStatus.FILLED,
                filled=order_amount,
                cost=amount * float(signal.price),
                fee=dry_fee,
                timestamp=datetime.now(),
                exchange=self.exchange_id,
            )
            logger.info(
                f"[DRY RUN] Order: {order_side.value} {order_amount} {signal.symbol} "
                f"(base={amount:.8f}) @ {signal.price}"
            )
        else:
            params = self._build_order_params(signal, order_side)
            try:
                order = self.connector.create_order(
                    symbol=signal.symbol,
                    side=order_side,
                    order_type=order_type,
                    amount=order_amount,
                    price=price,
                    params=params if params else None,
                )
                order = self._enrich_order(order, signal, order_amount, price)
            except OrderPlacementUncertain as e:
                # The exchange may have accepted the order. Remember the
                # client order id so a later tick can reconcile it instead of
                # resubmitting and risking a duplicate position.
                self._uncertain_orders[e.client_order_id or "unknown"] = {
                    "client_order_id": e.client_order_id,
                    "signal": signal,
                    "risk_check": risk_check,
                    "order_amount": order_amount,
                }
                error_msg = f"Order execution uncertain: {describe_exchange_error(e)}"
                logger.error(error_msg)
                return OrderResult.failure(error_msg)
            except Exception as e:
                error_msg = f"Order execution failed: {describe_exchange_error(e)}"
                logger.error(error_msg)
                return OrderResult.failure(error_msg)

        filled_units = _to_float(order.filled)
        if order.status == OrderStatus.FILLED and filled_units <= 0:
            filled_units = _to_float(order.amount, order_amount)
        if filled_units > 0:
            base_amount = self._to_base_amount(signal.symbol, filled_units)
        else:
            # Order submitted but not filled yet: no position change has
            # happened. The requested amount is still recorded for the UI.
            base_amount = 0.0
        recorded_amount = base_amount if base_amount > 0 else amount
        contracts = _to_float(order.amount, order_amount) if self._is_derivative() else None
        fill_price = _to_float(order.price, _to_float(signal.price))
        fee = _to_float(getattr(order, "fee", 0.0))
        if filled_units <= 0:
            fee = 0.0
        elif fee <= 0 and not self.dry_run:
            # Some venues omit the fee on order queries; fall back to the
            # configured taker/maker rate so PnL still accounts for costs.
            fee = abs(fill_price * base_amount) * self._estimated_fee_rate(order_side, order_type)

        trade = ExecutedTrade(
            order=order,
            signal=signal,
            risk_check=risk_check,
            base_amount=base_amount,
            contracts=contracts,
            fee=fee,
        )
        self._trade_history.append(trade)

        structured_logger.log_trade(
            trade_id=order.id or order.client_order_id,
            action="executed" if filled_units > 0 else "submitted",
            symbol=signal.symbol,
            side=order_side.value,
            amount=recorded_amount,
            price=fill_price,
            pnl=None,
            dry_run=self.dry_run,
            risk_level=risk_check.risk_level,
            contracts=contracts,
        )

        if order.status in (OrderStatus.OPEN, OrderStatus.PENDING, OrderStatus.PARTIALLY_FILLED):
            self._open_orders[order.id] = order
            if not self.dry_run:
                self._tracked_orders[order.id] = TrackedOrder(
                    order=order,
                    signal=signal,
                    risk_check=risk_check,
                    order_amount=order_amount,
                    accounted_units=filled_units,
                    fee_reported=fee,
                    client_order_id=order.client_order_id or "",
                )
            self._sync_open_order_count()

        if self.storage:
            cost = _to_float(order.cost)
            if cost <= 0 and fill_price and base_amount:
                cost = fill_price * base_amount
            try:
                self.storage.save_trade(
                    exchange=self.exchange_id,
                    symbol=signal.symbol,
                    order_id=order.id,
                    side=order.side.value,
                    price=order.price,
                    amount=recorded_amount,
                    cost=cost,
                    strategy=signal.reason,
                    contracts=contracts,
                    status=self._persisted_status(order),
                    config_id=self.config_id,
                    mode=self._execution_mode(),
                    fee=fee,
                )
            except Exception as e:
                # Persisting history must never break live order execution.
                logger.warning(f"Failed to persist trade history for {order.id}: {e}")

        if self.dry_run:
            mode = "DRY RUN"
        elif self.sandbox:
            mode = "SANDBOX"
        else:
            mode = "LIVE"
        contracts_text = f" ({contracts} contracts)" if contracts is not None else ""
        logger.info(
            f"Trade executed: {order_side.value} {recorded_amount:.8f} {signal.symbol}"
            f"{contracts_text} @ {fill_price:.2f} "
            f"| status={order.status.value} | Risk: {risk_check.risk_level} | {mode}"
        )
        return OrderResult.success_result(order, trade)

    def _enrich_order(self, order: Order, signal: Signal, order_amount: float,
                      limit_price: Optional[float]) -> Order:
        """Fill in fields exchanges omit from the create-order response.

        OKX returns only ordId/sCode/sMsg on placement, so ccxt's parsed
        order has no status/price/amount. Query the order once and fall back
        to the signal values if the query fails.
        """
        if order.symbol == "":
            order.symbol = signal.symbol
        if not order.amount:
            order.amount = order_amount
        if not order.price:
            order.price = float(limit_price or signal.price)
        if not order.client_order_id:
            order.client_order_id = getattr(order, "client_order_id", "") or ""

        if order.id:
            try:
                fetched = self.connector.get_order(order.id, signal.symbol)
                if fetched:
                    order.status = fetched.status
                    order.filled = fetched.filled or order.filled
                    order.remaining = fetched.remaining or order.remaining
                    order.cost = fetched.cost or order.cost
                    order.amount = fetched.amount or order.amount
                    if getattr(fetched, "fee", 0):
                        order.fee = fetched.fee
                        order.fee_currency = getattr(fetched, "fee_currency", "")
                    # Prefer the actual average/fill price when present.
                    if fetched.price:
                        order.price = float(fetched.price)
                    if getattr(fetched, "client_order_id", ""):
                        order.client_order_id = fetched.client_order_id
                    order.params = fetched.params
            except Exception as e:
                logger.warning(f"Failed to fetch order details for {order.id}: {e}")

        if order.status == OrderStatus.FILLED and not order.filled:
            order.filled = order.amount
        return order

    def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        """Cancel a single order and drop it from the local open-order map."""
        order = self._open_orders.get(order_id)
        target_symbol = symbol or (order.symbol if order else "")
        if self.dry_run:
            if order:
                order.status = OrderStatus.CANCELED
            self._open_orders.pop(order_id, None)
            self._sync_open_order_count()
            logger.info(f"[DRY RUN] Canceled order: {order_id}")
            return True
        try:
            self.connector.cancel_order(order_id, target_symbol)
            self._open_orders.pop(order_id, None)
            self._sync_open_order_count()
            logger.info(f"Canceled order: {order_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to cancel order {order_id}: {e}")
            return False

    def cancel_open_orders(self, symbol: Optional[str] = None) -> list[Order]:
        canceled = []
        orders_to_cancel = list(self._open_orders.items())

        for order_id, order in orders_to_cancel:
            if symbol and order.symbol != symbol:
                continue

            if self.dry_run:
                order.status = OrderStatus.CANCELED
                logger.info(f"[DRY RUN] Canceled order: {order_id}")
            else:
                try:
                    self.connector.cancel_order(order_id, order.symbol)
                    logger.info(f"Canceled order: {order_id}")
                except Exception as e:
                    logger.error(f"Failed to cancel order {order_id}: {e}")
                    continue

            self._open_orders.pop(order_id, None)
            canceled.append(order)

        self._sync_open_order_count()
        return canceled

    def sync_open_orders(self, symbol: Optional[str] = None) -> None:
        """Adopt exchange open orders and start tracking them.

        On restart the exchange may hold orders placed before the engine
        stopped. Without adopting them their fills would never update local
        position state, so each discovered order is added to the tracked map.
        """
        if self.dry_run:
            return
        try:
            open_orders = self.connector.get_open_orders(symbol or "")
            self._open_orders = {o.id: o for o in open_orders}
            self._sync_open_order_count()
            for order in open_orders:
                if order.id in self._tracked_orders:
                    continue
                side = order.side if isinstance(order.side, OrderSide) else (
                    OrderSide.BUY if str(order.side).lower() == "buy" else OrderSide.SELL
                )
                signal_type = SignalType.BUY if side == OrderSide.BUY else SignalType.SELL
                signal = Signal(
                    signal_type=signal_type,
                    symbol=order.symbol or symbol or self.config_id or "",
                    price=float(order.price or 0),
                    amount=self._to_base_amount(order.symbol or "", float(order.amount or 0)),
                    reason="adopted open order",
                )
                self._tracked_orders[order.id] = TrackedOrder(
                    order=order,
                    signal=signal,
                    risk_check=RiskCheckResult(approved=True, reason="adopted"),
                    order_amount=float(order.amount or 0),
                    accounted_units=float(order.filled or 0),
                    fee_reported=float(getattr(order, "fee", 0) or 0),
                    client_order_id=getattr(order, "client_order_id", "") or "",
                )
        except Exception as e:
            logger.error(f"Failed to sync open orders: {e}")

    def refresh_tracked_orders(self) -> list[tuple[TrackedOrder, Order, float, float]]:
        """Poll tracked exchange orders and return newly filled increments.

        Each returned tuple is ``(tracked, order, new_base_amount, fee_delta)``
        where ``new_base_amount`` is the incremental base-currency fill not yet
        accounted for by the engine. Orders that reach a terminal state are
        removed from tracking and their final status is written to storage.
        """
        if self.dry_run:
            return []
        updates: list[tuple[TrackedOrder, Order, float, float]] = []
        for order_id, tracked in list(self._tracked_orders.items()):
            try:
                fetched = self.connector.get_order(order_id, tracked.signal.symbol)
            except Exception as e:
                logger.warning(f"Failed to refresh order {order_id}: {e}")
                continue
            if fetched is None:
                continue
            tracked.order = fetched
            filled_units = _to_float(fetched.filled)
            if filled_units > tracked.accounted_units:
                delta_units = filled_units - tracked.accounted_units
                tracked.accounted_units = filled_units
                delta_base = self._to_base_amount(tracked.signal.symbol, delta_units)
                fee = _to_float(getattr(fetched, "fee", 0.0))
                fee_delta = max(fee - tracked.fee_reported, 0.0)
                tracked.fee_reported = max(tracked.fee_reported, fee)
                if delta_base > 0:
                    updates.append((tracked, fetched, delta_base, fee_delta))

            if fetched.status in TERMINAL_STATUSES:
                self._open_orders.pop(order_id, None)
                self._tracked_orders.pop(order_id, None)
                self._persist_order_update(tracked, fetched)
                if fetched.status in (OrderStatus.CANCELED, OrderStatus.REJECTED, OrderStatus.EXPIRED):
                    logger.info(
                        f"Tracked order {order_id} ended with status {fetched.status.value}"
                    )
            else:
                self._open_orders[order_id] = fetched
        self._sync_open_order_count()
        return updates

    def _persist_order_update(self, tracked: TrackedOrder, order: Order) -> None:
        if not self.storage:
            return
        filled_units = _to_float(order.filled)
        base_amount = self._to_base_amount(tracked.signal.symbol, filled_units) if filled_units > 0 else None
        cost = _to_float(order.cost) or None
        fee = _to_float(getattr(order, "fee", 0.0)) or None
        try:
            self.storage.update_trade_status(
                order.id,
                status=self._persisted_status(order),
                price=order.price or None,
                amount=base_amount,
                cost=cost,
                fee=fee,
            )
        except Exception as e:
            logger.warning(f"Failed to persist order update for {order.id}: {e}")

    def reconcile_uncertain_orders(self) -> list[tuple[dict, Order]]:
        """Resolve orders whose submission outcome was unknown.

        Looks each one up by client order id. Found orders are adopted into
        tracking so their fills are accounted for; missing ones are dropped so
        the engine can trade again.
        """
        if self.dry_run or not self._uncertain_orders:
            return []
        resolved: list[tuple[dict, Order]] = []
        for key, meta in list(self._uncertain_orders.items()):
            client_id = meta.get("client_order_id") or ""
            symbol = meta["signal"].symbol
            try:
                order = self.connector.get_order_by_client_id(client_id, symbol)
            except Exception as e:
                logger.warning(f"Failed to reconcile uncertain order {client_id}: {e}")
                continue
            if order is None:
                logger.info(f"Uncertain order {client_id} not found on exchange; dropping")
                self._uncertain_orders.pop(key, None)
                continue
            order = self._enrich_order(order, meta["signal"], meta["order_amount"], None)
            self._uncertain_orders.pop(key, None)
            self._open_orders[order.id] = order
            self._tracked_orders[order.id] = TrackedOrder(
                order=order,
                signal=meta["signal"],
                risk_check=meta["risk_check"],
                order_amount=meta["order_amount"],
                accounted_units=0.0,
                client_order_id=client_id,
            )
            resolved.append((meta, order))
        self._sync_open_order_count()
        return resolved

    def has_pending_orders(self) -> bool:
        return bool(self._tracked_orders or self._uncertain_orders)

    def get_open_orders(self) -> list[Order]:
        return list(self._open_orders.values())

    def get_trade_history(self) -> list[ExecutedTrade]:
        return self._trade_history

    @staticmethod
    def _signal_to_order_side(signal: Signal) -> Optional[OrderSide]:
        mapping = {
            SignalType.BUY: OrderSide.BUY,
            SignalType.SELL: OrderSide.SELL,
            SignalType.CLOSE_LONG: OrderSide.SELL,
            SignalType.CLOSE_SHORT: OrderSide.BUY,
        }
        return mapping.get(signal.signal_type)

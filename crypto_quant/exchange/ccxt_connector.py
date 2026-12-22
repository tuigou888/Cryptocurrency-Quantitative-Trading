import time
from datetime import datetime
from typing import Callable, Dict, Optional

import ccxt

from exchange.factory import create_exchange_instance
from exchange.base import (
    BaseExchange, Ticker, OHLCV, Order, Position, Balance,
    AccountInfo, OrderSide, OrderType, OrderStatus, MarketType,
)
from config.settings import settings
from utils.logger import logger
from utils.circuit_breaker import CircuitBreaker
from utils.api_client import with_exponential_backoff
from utils.structured_logging import structured_logger
from config.constants import TradingConstants


# Exceptions that should trigger a retry
RETRYABLE_EXCEPTIONS = (
    ccxt.NetworkError,
    ccxt.ExchangeError,
    ccxt.RequestTimeout,
)

# Exceptions that should NOT be retried (client-side errors)
NON_RETRYABLE_EXCEPTIONS = (
    ccxt.InsufficientFunds,
    ccxt.InvalidOrder,
    ccxt.AuthenticationError,
)


class CcxtConnector(BaseExchange):
    def __init__(
        self,
        exchange_id: str,
        market_type: MarketType = MarketType.SPOT,
        *,
        public_only=False,
        exchange_config: Optional[dict] = None,
    ):
        self.public_only = public_only
        self.exchange_id = exchange_id
        self.market_type = market_type
        self.exchange_config = exchange_config
        self._exchange = self._create_exchange()
        self._circuit_breaker = CircuitBreaker(
            failure_threshold=5,
            recovery_timeout_seconds=60.0,
        )

    def _create_exchange(self) -> ccxt.Exchange:
        if self.public_only:
            exchange_config = settings.exchanges.get(self.exchange_id)
            if not exchange_config:
                raise ValueError(f"Exchange '{self.exchange_id}' not found in config")
            return create_exchange_instance(
                exchange_id=self.exchange_id,
                public_only=True,
                options=exchange_config.get("public_options", {}),
                rate_limit=exchange_config.get("rate_limit", 1000),
            )

        # Prefer an explicit config (e.g. a saved sandbox/demo account) over
        # the static exchanges.yaml credentials.
        exchange_config = self.exchange_config or settings.exchanges.get(self.exchange_id)
        if not exchange_config:
            raise ValueError(f"Exchange '{self.exchange_id}' not found in config")

        exchange = create_exchange_instance(
            exchange_id=exchange_config.get("exchange_id", self.exchange_id),
            api_key=exchange_config.get("api_key", ""),
            secret=exchange_config.get("secret", ""),
            password=exchange_config.get("password", ""),
            rate_limit=exchange_config.get("rate_limit", 1000),
            options=exchange_config.get("options", {}),
            sandbox=exchange_config.get("sandbox", False),
            market_type=self.market_type,
        )

        logger.info(f"Exchange connector created: {self.exchange_id} ({self.market_type.value})")
        return exchange

    @property
    def exchange(self) -> ccxt.Exchange:
        return self._exchange

    def _with_retry(self, func: Callable, max_retries: int = 3, backoff_base: float = 1.0):
        """Execute a function with retry logic for transient errors.

        Retries on: NetworkError, ExchangeError, RequestTimeout
        Does NOT retry on: InsufficientFunds, InvalidOrder, AuthenticationError
        """
        last_error = None
        for attempt in range(max_retries):
            try:
                return func()
            except NON_RETRYABLE_EXCEPTIONS as e:
                # Client-side errors - do not retry
                logger.error(f"Non-retryable error: {type(e).__name__}: {e}")
                raise
            except RETRYABLE_EXCEPTIONS as e:
                last_error = e
                if attempt < max_retries - 1:
                    delay = backoff_base * (2 ** attempt)
                    logger.warning(
                        f"{func.__name__} attempt {attempt + 1}/{max_retries} failed: "
                        f"{type(e).__name__}: {e}, retrying in {delay}s"
                    )
                    time.sleep(delay)
                else:
                    logger.error(
                        f"{func.__name__} failed after {max_retries} attempts: "
                        f"{type(e).__name__}: {e}"
                    )
            except Exception as e:
                logger.error(f"Unexpected error in {func.__name__}: {type(e).__name__}: {e}")
                raise

        raise last_error

    def _convert_side(self, side: OrderSide) -> str:
        return side.value

    def _convert_order_type(self, order_type: OrderType) -> str:
        return order_type.value

    def _parse_order(self, raw: dict) -> Order:
        status_map = {
            "open": OrderStatus.OPEN,
            "closed": OrderStatus.FILLED,
            "canceled": OrderStatus.CANCELED,
            "rejected": OrderStatus.REJECTED,
            "expired": OrderStatus.EXPIRED,
        }
        raw_status = raw.get("status", "")
        status = status_map.get(raw_status, OrderStatus.PENDING)

        side = OrderSide.BUY if raw.get("side") == "buy" else OrderSide.SELL
        otype = OrderType.MARKET if raw.get("type") == "market" else OrderType.LIMIT

        ts = raw.get("timestamp")
        timestamp = datetime.fromtimestamp(ts / 1000) if ts else datetime.now()

        return Order(
            id=str(raw.get("id", "")),
            symbol=raw.get("symbol", ""),
            side=side,
            order_type=otype,
            price=float(raw.get("price", 0) or 0),
            amount=float(raw.get("amount", 0) or 0),
            status=status,
            filled=float(raw.get("filled", 0) or 0),
            remaining=float(raw.get("remaining", 0) or 0),
            cost=float(raw.get("cost", 0) or 0),
            timestamp=timestamp,
            exchange=self.exchange_id,
            params=raw.get("info", {}),
        )

    def _parse_ticker(self, raw: dict) -> Ticker:
        ts = raw.get("timestamp")
        timestamp = datetime.fromtimestamp(ts / 1000) if ts else datetime.now()
        return Ticker(
            symbol=raw.get("symbol", ""),
            last=float(raw.get("last", 0) or 0),
            bid=float(raw.get("bid", 0) or 0),
            ask=float(raw.get("ask", 0) or 0),
            high=float(raw.get("high", 0) or 0),
            low=float(raw.get("low", 0) or 0),
            volume=float(raw.get("baseVolume", 0) or 0),
            timestamp=timestamp,
            exchange=self.exchange_id,
        )

    def get_ticker(self, symbol: str) -> Ticker:
        if not self._circuit_breaker.can_execute():
            raise RuntimeError(f"Circuit breaker open for {self.exchange_id}")

        last_error = None
        for attempt in range(3):
            try:
                raw = self._exchange.fetch_ticker(symbol)
                self._circuit_breaker.record_success()
                return self._parse_ticker(raw)
            except ccxt.BaseError as e:
                last_error = e
                if attempt < 2:
                    delay = 1.0 * (2 ** attempt)
                    logger.warning(f"Ticker fetch attempt {attempt + 1} failed: {e}, retrying in {delay}s")
                    time.sleep(delay)
                else:
                    self._circuit_breaker.record_failure()
                    logger.error(f"Failed to fetch ticker for {symbol} after 3 attempts: {e}")
            except Exception as e:
                self._circuit_breaker.record_failure()
                logger.error(f"Unexpected error fetching ticker for {symbol}: {e}")
                raise

        raise last_error

    def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> list:
        if not self._circuit_breaker.can_execute():
            raise RuntimeError(f"Circuit breaker open for {self.exchange_id}")

        last_error = None
        attempts = 1 if self.public_only else 3
        params = {}
        if self.public_only and limit > 1000:
            params = {"paginate": True, "paginationCalls": (limit + 999) // 1000, "maxRetries": 1}
        for attempt in range(attempts):
            try:
                raw_candles = self._exchange.fetch_ohlcv(symbol, timeframe, limit=limit, params=params)
                self._circuit_breaker.record_success()
                candles = []
                for c in raw_candles:
                    candles.append(OHLCV(
                        timestamp=datetime.fromtimestamp(c[0] / 1000),
                        open=c[1],
                        high=c[2],
                        low=c[3],
                        close=c[4],
                        volume=c[5],
                    ))
                return candles
            except ccxt.BaseError as e:
                last_error = e
                if attempt + 1 < attempts:
                    delay = 1.0 * (2 ** attempt)
                    logger.warning(f"OHLCV fetch attempt {attempt + 1} failed: {e}, retrying in {delay}s")
                    time.sleep(delay)
                else:
                    self._circuit_breaker.record_failure()
                    logger.error(f"Failed to fetch OHLCV for {symbol}: {type(e).__name__}")
            except Exception as e:
                self._circuit_breaker.record_failure()
                logger.error(f"Unexpected error fetching OHLCV for {symbol}: {e}")
                raise

        raise last_error

    def get_order_book(self, symbol: str, limit: int = 20) -> dict:
        return self._with_retry(
            lambda: self._exchange.fetch_order_book(symbol, limit)
        )

    def create_order(self, symbol: str, side: OrderSide, order_type: OrderType,
                     amount: float, price: Optional[float] = None, params: dict = None) -> Order:
        params = params or {}

        def _create():
            raw = self._exchange.create_order(
                symbol=symbol,
                type=self._convert_order_type(order_type),
                side=self._convert_side(side),
                amount=amount,
                price=price,
                params=params,
            )
            order = self._parse_order(raw)
            log_symbol = order.symbol or symbol
            log_amount = order.amount or amount
            log_price = order.price or price
            price_text = f"@ {log_price}" if log_price else "@ market"
            logger.info(f"Order created: {order.side.value} {log_amount} {log_symbol} {price_text}")
            structured_logger.audit(
                action="order_created",
                entity="order",
                entity_id=order.id,
                details={
                    "symbol": log_symbol,
                    "side": order.side.value,
                    "type": order.order_type.value,
                    "amount": log_amount,
                    "price": log_price or 0,
                    "exchange": self.exchange_id,
                },
            )
            return order

        try:
            return self._with_retry(_create)
        except Exception as e:
            structured_logger.audit(
                action="order_creation_failed",
                entity="order",
                entity_id="unknown",
                details={
                    "symbol": symbol,
                    "side": side.value,
                    "amount": amount,
                    "price": price,
                    "exchange": self.exchange_id,
                    "error": str(e),
                },
            )
            raise

    def cancel_order(self, order_id: str, symbol: str) -> Order:
        def _cancel():
            raw = self._exchange.cancel_order(order_id, symbol)
            order = self._parse_order(raw)
            logger.info(f"Order canceled: {order_id}")
            structured_logger.audit(
                action="order_canceled",
                entity="order",
                entity_id=order_id,
                details={
                    "symbol": symbol,
                    "exchange": self.exchange_id,
                },
            )
            return order

        try:
            return self._with_retry(_cancel)
        except Exception as e:
            structured_logger.audit(
                action="order_cancellation_failed",
                entity="order",
                entity_id=order_id,
                details={
                    "symbol": symbol,
                    "exchange": self.exchange_id,
                    "error": str(e),
                },
            )
            raise

    def get_order(self, order_id: str, symbol: str) -> Order:
        return self._with_retry(
            lambda: self._parse_order(self._exchange.fetch_order(order_id, symbol))
        )

    def get_orders(self, symbol: str) -> list:
        return self._with_retry(
            lambda: [self._parse_order(o) for o in self._exchange.fetch_orders(symbol)]
        )

    def get_open_orders(self, symbol: str) -> list:
        return self._with_retry(
            lambda: [self._parse_order(o) for o in self._exchange.fetch_open_orders(symbol)]
        )

    def get_balance(self) -> AccountInfo:
        def _fetch_balance():
            raw = self._exchange.fetch_balance()
            balances = []
            for currency, amounts in raw.items():
                if currency in ("free", "used", "total", "info"):
                    continue
                if isinstance(amounts, dict):
                    balances.append(Balance(
                        currency=currency,
                        free=float(amounts.get("free", 0) or 0),
                        used=float(amounts.get("used", 0) or 0),
                        total=float(amounts.get("total", 0) or 0),
                    ))
                elif isinstance(amounts, (int, float)):
                    if amounts > 0:
                        balances.append(Balance(
                            currency=currency,
                            free=float(raw.get("free", {}).get(currency, 0) or 0),
                            used=float(raw.get("used", {}).get(currency, 0) or 0),
                            total=float(amounts),
                        ))

            total_equity = float(raw.get("total", {}).get("USDT", 0) or 0)

            return AccountInfo(
                balances=balances,
                total_equity=total_equity,
            )

        return self._with_retry(_fetch_balance)

    def get_positions(self, symbols: list = None) -> list:
        def _fetch_positions():
            if self.market_type == MarketType.SPOT:
                return []

            raw_positions = self._exchange.fetch_positions(symbols)
            positions = []
            for p in raw_positions:
                symbol = p.get("symbol", "")
                contracts = float(p.get("contracts", 0) or 0)
                contract_size = float(p.get("contractSize", 0) or 0)
                if contract_size <= 0:
                    try:
                        market = self._exchange.market(symbol) if symbol else None
                        contract_size = float(market.get("contractSize") or 1) if market else 1.0
                    except Exception:
                        contract_size = 1.0
                positions.append(Position(
                    symbol=symbol,
                    side=p.get("side", ""),
                    size=contracts * contract_size,
                    entry_price=float(p.get("entryPrice", 0) or 0),
                    mark_price=float(p.get("markPrice", 0) or 0),
                    unrealized_pnl=float(p.get("unrealizedPnl", 0) or 0),
                    leverage=int(p.get("leverage", 1) or 1),
                    liquidation_price=float(p.get("liquidationPrice", 0) or 0),
                    exchange=self.exchange_id,
                ))
            return positions

        return self._with_retry(_fetch_positions)

    def set_leverage(self, symbol: str, leverage: int) -> bool:
        def _set_leverage():
            if hasattr(self._exchange, "set_leverage"):
                self._exchange.set_leverage(leverage, symbol)
                logger.info(f"Leverage set to {leverage}x for {symbol}")
                return True
            logger.warning(f"set_leverage not supported for {self.exchange_id}")
            return False

        try:
            return self._with_retry(_set_leverage)
        except Exception:
            return False

    def get_markets(self) -> list:
        return self._with_retry(
            lambda: list(self._exchange.load_markets().keys())
        )

    def health_check(self) -> bool:
        """Ping exchange to verify connection health."""
        try:
            self._exchange.fetch_ticker(TradingConstants.DEFAULT_SYMBOL)
            return True
        except Exception:
            return False


class ExchangeFactory:
    _instances: Dict[str, CcxtConnector] = {}
    _created_at: Dict[str, float] = {}
    DEFAULT_TTL_SECONDS = 1800  # 30 minutes

    @staticmethod
    def create_public(exchange_id: str) -> CcxtConnector:
        return CcxtConnector(exchange_id, public_only=True)

    @classmethod
    def create(cls, exchange_id: str, market_type: MarketType = MarketType.SPOT) -> CcxtConnector:
        key = f"{exchange_id}_{market_type.value}"
        return cls.get_or_create(key, exchange_id, market_type)

    @classmethod
    def create_from_config(cls, config_id: str) -> CcxtConnector:
        """Create (or reuse) a connector for a saved exchange config.

        Saved configs carry their own credentials and ``sandbox`` flag, so
        this is the path used by automated trading against demo accounts.
        """
        from exchange.config_manager import get_exchange_config, market_type_from_config

        cfg = get_exchange_config(config_id)
        if not cfg:
            raise ValueError(f"Exchange config '{config_id}' not found")

        exchange_id = cfg.get("exchange_id") or cfg.get("id")
        if not exchange_id:
            raise ValueError(f"Exchange config '{config_id}' is missing exchange_id")

        market_type = market_type_from_config(cfg)
        key = f"config_{config_id}_{market_type.value}"
        now = time.time()
        if key in cls._instances:
            if now - cls._created_at.get(key, 0) < cls.DEFAULT_TTL_SECONDS:
                return cls._instances[key]
            del cls._instances[key]
            del cls._created_at[key]

        cls._instances[key] = CcxtConnector(
            exchange_id, market_type, exchange_config=cfg
        )
        cls._created_at[key] = now
        return cls._instances[key]

    @classmethod
    def get_or_create(cls, key: str, exchange_id: str, market_type: MarketType) -> CcxtConnector:
        now = time.time()
        if key in cls._instances:
            age = now - cls._created_at.get(key, 0)
            if age < cls.DEFAULT_TTL_SECONDS:
                return cls._instances[key]
            # TTL expired, rebuild
            logger.info(f"Exchange connection expired for {key}, rebuilding...")
            del cls._instances[key]
            del cls._created_at[key]

        cls._instances[key] = CcxtConnector(exchange_id, market_type)
        cls._created_at[key] = now
        return cls._instances[key]

    @classmethod
    def reset_config(cls, config_id: str) -> None:
        """Remove cached connectors created from a saved exchange config."""
        for key in list(cls._instances.keys()):
            if key.startswith(f"config_{config_id}_"):
                cls._instances.pop(key, None)
                cls._created_at.pop(key, None)

    @classmethod
    def reset(cls):
        cls._instances.clear()
        cls._created_at.clear()

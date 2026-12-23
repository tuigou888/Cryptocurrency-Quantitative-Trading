from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Dict, Any, Union, TypedDict

import pandas as pd
import numpy as np

from exchange.base import OrderSide, OrderType
from utils.structured_logging import structured_logger


class StrategyParams(TypedDict, total=False):
    """TypedDict for strategy configuration parameters."""
    symbol: str
    timeframe: str
    capital: float
    risk_pct: float


class StrategyInfo(TypedDict):
    """TypedDict for strategy metadata."""
    name: str
    params: Dict[str, Any]
    position_side: Optional[str]
    position_size: float
from config.constants import TradingConstants


class SignalType(Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    CLOSE_LONG = "close_long"
    CLOSE_SHORT = "close_short"


@dataclass
class Signal:
    signal_type: SignalType
    symbol: str
    price: float
    amount: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    order_type: OrderType = OrderType.MARKET
    confidence: float = 1.0
    reason: str = ""
    timestamp: Optional[pd.Timestamp] = None
    reduce_only: Optional[bool] = None
    position_side: Optional[str] = None


@dataclass
class StrategyState:
    position_side: Optional[str] = None
    position_size: float = 0.0
    entry_price: float = 0.0
    unrealized_pnl: float = 0.0
    indicators: Dict[str, Any] = field(default_factory=dict)


class BaseStrategy(ABC):
    strategy_id: str = ""
    display_name: str = ""

    def __init_subclass__(cls, strategy_id: str = None, display_name: str = None, **kwargs):
        super().__init_subclass__(**kwargs)
        if strategy_id:
            from strategy.registry import StrategyRegistry
            cls.strategy_id = strategy_id
            cls.display_name = display_name or cls.__name__
            StrategyRegistry.register(strategy_id, cls, display_name or cls.__name__)

    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        self.name = name
        self.params = params or {}
        self.state = StrategyState()
        self._data: Optional[pd.DataFrame] = None
        self.indicators: Optional[pd.DataFrame] = None

    @property
    def data(self) -> Optional[pd.DataFrame]:
        return self._data

    @data.setter
    def data(self, value: pd.DataFrame):
        self._data = value

    def set_param(self, key: str, value: Any) -> None:
        self.params[key] = value

    def get_param(self, key: str, default: Any = None) -> Any:
        return self.params.get(key, default)

    @abstractmethod
    def calculate_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        pass

    @abstractmethod
    def generate_signal(self, data: pd.DataFrame) -> Signal:
        pass

    def on_start(self) -> None:
        """Called when strategy starts. Override in subclass."""
        pass

    def on_stop(self) -> None:
        """Called when strategy stops. Override in subclass."""
        pass

    def on_bar(self, data: pd.DataFrame) -> None:
        """Called on each new bar. Override in subclass for custom bar logic."""
        pass

    def on_tick(self, data: pd.DataFrame) -> Optional[Signal]:
        self._data = data
        data_with_indicators = self.calculate_indicators(data)
        signal = self.generate_signal(data_with_indicators)
        if signal and signal.timestamp is None and not data.empty:
            signal.timestamp = data.index[-1]
        if signal and signal.signal_type != SignalType.HOLD:
            structured_logger.log_trade(
                trade_id=f"signal_{self.strategy_id}_{id(signal)}",
                action="generated",
                symbol=signal.symbol,
                side=signal.signal_type.value,
                amount=signal.amount,
                price=signal.price,
                pnl=None,
                strategy=self.strategy_id,
                confidence=signal.confidence,
                reason=signal.reason,
            )
        return signal

    def on_tick_with_index(self, idx: int) -> Optional[Signal]:
        if self.indicators is None:
            return None
        window = self.indicators.iloc[:idx + 1]
        self._data = window
        signal = self.generate_signal(window)
        if signal and signal.timestamp is None and idx >= 0:
            signal.timestamp = self.indicators.index[idx]
        return signal

    def reset(self) -> None:
        self.state = StrategyState()
        self._data = None
        self.indicators = None

    def info(self) -> StrategyInfo:
        return {
            "name": self.name,
            "params": self.params,
            "position_side": self.state.position_side,
            "position_size": self.state.position_size,
        }

    # ------------------------------------------------------------------
    # Helper methods to reduce boilerplate in subclasses
    # ------------------------------------------------------------------

    @staticmethod
    def _check_insufficient_data(data: pd.DataFrame, min_bars: int) -> bool:
        """Return ``True`` when *data* has fewer than *min_bars* rows."""
        return len(data) < min_bars

    def _resolve_symbol(self) -> str:
        """Get the trading symbol from params, falling back to the default."""
        return self.params.get("symbol", TradingConstants.DEFAULT_SYMBOL)

    def _default_hold_signal(self, symbol: str = "", price: float = 0) -> Signal:
        """Create a standard HOLD signal."""
        return Signal(signal_type=SignalType.HOLD, symbol=symbol, price=price)

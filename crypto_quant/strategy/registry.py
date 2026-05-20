"""Unified strategy registry with auto-discovery via __init_subclass__.

All strategy classes extending BaseStrategy are automatically registered
when they pass strategy_id and display_name as class parameters.
"""
from __future__ import annotations
from typing import Dict, Type, List, Optional, Any, TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from strategy.base import BaseStrategy


class StrategyInfo(TypedDict):
    """TypedDict for strategy registry entries."""
    name: str
    cls: Type[BaseStrategy]


class StrategyRegistry:
    """Central registry for all trading strategies.

    Usage:
        class MyStrategy(BaseStrategy, strategy_id="my_strat", display_name="My Strategy"):
            ...

        StrategyRegistry.get("my_strat")       # -> MyStrategy class
        StrategyRegistry.get_info("my_strat")  # -> {"name": "My Strategy", "cls": MyStrategy}
        StrategyRegistry.list_all()            # -> {"my_strat": {...}, ...}
        StrategyRegistry.list_ids()            # -> ["my_strat", ...]
    """

    _strategies: Dict[str, StrategyInfo] = {}

    @classmethod
    def register(cls, strategy_id: str, strategy_cls: Type[BaseStrategy], display_name: str) -> None:
        """Manually register a strategy class."""
        cls._strategies[strategy_id] = {
            "name": display_name,
            "cls": strategy_cls,
        }

    @classmethod
    def get(cls, strategy_id: str) -> Type[BaseStrategy]:
        """Get strategy class by ID."""
        entry = cls._strategies.get(strategy_id)
        if not entry:
            raise ValueError(
                f"Strategy '{strategy_id}' not found. Available: {list(cls._strategies.keys())}"
            )
        return entry["cls"]

    @classmethod
    def get_info(cls, strategy_id: str) -> Optional[StrategyInfo]:
        """Get strategy info dict by ID."""
        return cls._strategies.get(strategy_id)

    @classmethod
    def list_all(cls) -> Dict[str, StrategyInfo]:
        """Return a copy of all registered strategies."""
        return dict(cls._strategies)

    @classmethod
    def list_ids(cls) -> List[str]:
        """Return list of all registered strategy IDs."""
        return list(cls._strategies.keys())

    @classmethod
    def clear(cls) -> None:
        """Clear all registrations (mainly for testing)."""
        cls._strategies.clear()

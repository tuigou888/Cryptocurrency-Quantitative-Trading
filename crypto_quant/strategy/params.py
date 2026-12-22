"""Shared parameter specifications and validation for trading strategies.

Both the backtest API and the live trading controller validate user supplied
strategy parameters against these specs, keeping behaviour consistent across
the UI, REST API and CLI.
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Tuple

import math


class StrategyParamError(ValueError):
    """Raised when a strategy parameter fails validation."""

    def __init__(self, field: str, message: str, value=None):
        self.field = field
        self.message = message
        self.value = value
        super().__init__(f"{field}: {message}")


# Each entry maps a parameter name to (kind, min, max).
# kind is "int" or "float".
STRATEGY_PARAM_SPECS: Dict[str, Dict[str, Tuple[str, float, float]]] = {
    "ma_cross": {
        "fast_period": ("int", 1, 500),
        "slow_period": ("int", 2, 1000),
    },
    "rsi": {
        "period": ("int", 2, 200),
        "oversold": ("float", 0.0, 50.0),
        "overbought": ("float", 50.0, 100.0),
    },
    "grid": {
        "grid_num": ("int", 2, 200),
        "grid_range_pct": ("float", 0.001, 1.0),
        "amount_per_grid": ("float", 1e-9, 1_000_000.0),
    },
    "macd": {
        "fast_period": ("int", 1, 200),
        "slow_period": ("int", 2, 400),
        "signal_period": ("int", 1, 200),
    },
}


def _coerce_number(key: str, value: Any, kind: str, low: float, high: float) -> float:
    if isinstance(value, bool):
        raise StrategyParamError(key, f"策略参数 {key} 必须是数字", value)
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            raise StrategyParamError(key, f"策略参数 {key} 必须是数字", value)
    if not isinstance(value, (int, float)):
        raise StrategyParamError(key, f"策略参数 {key} 必须是数字", value)

    if not math.isfinite(value):
        raise StrategyParamError(key, f"策略参数 {key} 必须是有限数字", value)

    if kind == "int":
        if isinstance(value, float) and not value.is_integer():
            raise StrategyParamError(key, f"策略参数 {key} 必须是整数", value)
        value = int(value)

    if value < low or value > high:
        raise StrategyParamError(key, f"策略参数 {key} 必须在 {low} 到 {high} 之间，当前值: {value}", value)
    return value


def validate_strategy_params(strategy_id: str, params: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Validate and normalize strategy parameters.

    Raises ``ValidationError`` for unknown parameters, non-numeric values or
    values outside the documented range. Cross-field constraints are checked
    as well (for example ``fast_period`` must be smaller than ``slow_period``).
    """
    if params is None:
        return {}
    if not isinstance(params, Mapping):
        raise StrategyParamError("params", "策略参数必须是 JSON 对象", params)

    specs = STRATEGY_PARAM_SPECS.get(strategy_id, {})
    validated: Dict[str, Any] = {}
    for key, value in params.items():
        if not isinstance(key, str):
            continue
        if key not in specs:
            raise StrategyParamError(key, f"未知策略参数: {key}", value)
        kind, low, high = specs[key]
        validated[key] = _coerce_number(key, value, kind, low, high)

    if strategy_id == "ma_cross" and "fast_period" in validated and "slow_period" in validated:
        if validated["fast_period"] >= validated["slow_period"]:
            raise StrategyParamError("fast_period", "快速均线周期必须小于慢速均线周期")

    if strategy_id == "rsi" and "oversold" in validated and "overbought" in validated:
        if validated["oversold"] >= validated["overbought"]:
            raise StrategyParamError("oversold", "超卖阈值必须小于超买阈值")

    if strategy_id == "macd" and "fast_period" in validated and "slow_period" in validated:
        if validated["fast_period"] >= validated["slow_period"]:
            raise StrategyParamError("fast_period", "MACD 快线周期必须小于慢线周期")

    return validated


def strategy_kwargs(strategy_id: str, params: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Return constructor kwargs for a strategy after validating parameters."""
    clean = validate_strategy_params(strategy_id, params)
    defaults = {
        "ma_cross": {"fast_period": 10, "slow_period": 30},
        "rsi": {"period": 14, "oversold": 30.0, "overbought": 70.0},
        "grid": {"grid_num": 10, "grid_range_pct": 0.05},
        "macd": {"fast_period": 12, "slow_period": 26, "signal_period": 9},
    }.get(strategy_id, {})
    kwargs: Dict[str, Any] = {}
    for key, default in defaults.items():
        value = clean.get(key, default)
        if key in ("fast_period", "slow_period", "period", "signal_period", "grid_num"):
            kwargs[key] = int(value)
        else:
            kwargs[key] = float(value)
    return kwargs

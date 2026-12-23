import pandas as pd
import numpy as np

from strategy.base import BaseStrategy, Signal, SignalType
from config.constants import TradingConstants


class GridStrategy(BaseStrategy, strategy_id="grid", display_name="网格交易"):
    def __init__(self, grid_num: int = 10, grid_range_pct: float = 0.05,
                 amount_per_grid: float = 0.001, **kwargs):
        super().__init__(
            name="Grid",
            params={
                "grid_num": grid_num,
                "grid_range_pct": grid_range_pct,
                "amount_per_grid": amount_per_grid,
                "center_price": None,
            },
        )
        self._grid_levels = []
        self._filled_grids = set()
        self._auto_center = True

    def set_param(self, key: str, value) -> None:
        super().set_param(key, value)
        if key == "center_price":
            self._auto_center = value is None

    def _configure_levels(self, center: float) -> tuple[float, float]:
        grid_num = self.params["grid_num"]
        range_pct = self.params["grid_range_pct"]
        upper = center * (1 + range_pct)
        lower = center * (1 - range_pct)
        step = (upper - lower) / grid_num
        self._grid_levels = [lower + i * step for i in range(grid_num + 1)]
        return lower, upper

    def calculate_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        center = self.params["center_price"]

        if center is None:
            # The automatic center is initialized causally from the first bar
            # seen by generate_signal(), not from the last row of a preloaded
            # (possibly future-containing) backtest DataFrame. Keep indicator
            # columns causal as well until that per-bar initialization happens.
            if data.empty:
                df["grid_center"] = np.nan
                df["grid_upper"] = np.nan
                df["grid_lower"] = np.nan
                return df
            provisional_center = float(data["close"].iloc[0])
            lower, upper = self._configure_levels(provisional_center)
            df["grid_center"] = provisional_center
            df["grid_upper"] = upper
            df["grid_lower"] = lower
            return df

        lower, upper = self._configure_levels(float(center))
        df["grid_center"] = center
        df["grid_upper"] = upper
        df["grid_lower"] = lower
        return df

    def generate_signal(self, data: pd.DataFrame) -> Signal:
        if data.empty:
            return self._default_hold_signal()

        center = self.params["center_price"]
        if center is None:
            center = float(data["close"].iloc[-1])
            self.params["center_price"] = center
            self._auto_center = True
            self._configure_levels(float(center))
        elif not self._grid_levels:
            self._configure_levels(float(center))

        current = data.iloc[-1]
        price = current["close"]
        symbol = self._resolve_symbol()
        amount = self.params["amount_per_grid"]

        # Take profit: sell a filled grid once price rises one grid step.
        for key in sorted(self._filled_grids):
            if key + 1 < len(self._grid_levels) and price >= self._grid_levels[key + 1]:
                self._filled_grids.discard(key)
                return Signal(
                    signal_type=SignalType.SELL,
                    symbol=symbol,
                    price=price,
                    amount=amount,
                    reason=(
                        f"Grid sell at level {key + 1}: price={price:.2f} "
                        f"reached {self._grid_levels[key + 1]:.2f}"
                    ),
                )

        # Buy below center when price enters an unfilled grid.
        if center is not None and price < center:
            grid_key = 0
            for i in range(len(self._grid_levels) - 1):
                lower = self._grid_levels[i]
                upper = self._grid_levels[i + 1]
                if lower <= price < upper:
                    grid_key = i
                    break
            if grid_key not in self._filled_grids:
                self._filled_grids.add(grid_key)
                return Signal(
                    signal_type=SignalType.BUY,
                    symbol=symbol,
                    price=price,
                    amount=amount,
                    reason=(
                        f"Grid buy at level {grid_key}: price={price:.2f} "
                        f"in [{self._grid_levels[grid_key]:.2f}, "
                        f"{self._grid_levels[grid_key + 1]:.2f})"
                    ),
                )

        return self._default_hold_signal(symbol=symbol, price=price)

    def reset(self):
        super().reset()
        if self._auto_center:
            self.params["center_price"] = None
        self._auto_center = self.params["center_price"] is None
        self._grid_levels = []
        self._filled_grids = set()

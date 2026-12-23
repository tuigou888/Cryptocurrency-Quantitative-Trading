import pandas as pd
import numpy as np

from strategy.base import BaseStrategy, Signal, SignalType
from config.constants import TradingConstants


class RSIStrategy(BaseStrategy, strategy_id="rsi", display_name="RSI超买超卖"):
    def __init__(self, period: int = 14, oversold: float = 30, overbought: float = 70, **kwargs):
        super().__init__(
            name="RSI",
            params={
                "period": period,
                "oversold": oversold,
                "overbought": overbought,
            },
        )

    def calculate_indicators(self, data: pd.DataFrame) -> pd.DataFrame:
        df = data.copy()
        period = self.params["period"]

        delta = df["close"].diff()
        gain = delta.where(delta > 0, 0.0)
        loss = -delta.where(delta < 0, 0.0)

        avg_gain = gain.rolling(window=period, min_periods=period).mean()
        avg_loss = loss.rolling(window=period, min_periods=period).mean()

        for i in range(period, len(df)):
            if i >= period and not pd.isna(avg_gain.iloc[i - 1]) and avg_loss.iloc[i - 1] != 0:
                avg_gain.iloc[i] = (avg_gain.iloc[i - 1] * (period - 1) + gain.iloc[i]) / period
                avg_loss.iloc[i] = (avg_loss.iloc[i - 1] * (period - 1) + loss.iloc[i]) / period

        rs = avg_gain / avg_loss.replace(0, np.nan)
        df["rsi"] = 100 - (100 / (1 + rs))
        zero_loss = avg_loss == 0
        df.loc[zero_loss & (avg_gain > 0), "rsi"] = 100.0
        df.loc[zero_loss & (avg_gain == 0), "rsi"] = 50.0
        return df

    def generate_signal(self, data: pd.DataFrame) -> Signal:
        min_bars = self.params["period"] + 1
        if self._check_insufficient_data(data, min_bars):
            return self._default_hold_signal()

        current = data.iloc[-1]
        prev = data.iloc[-2]
        symbol = self._resolve_symbol()

        if pd.isna(current.get("rsi")):
            return self._default_hold_signal(symbol=symbol, price=current["close"])

        rsi = current["rsi"]
        rsi_prev = prev.get("rsi", 50)
        oversold = self.params["oversold"]
        overbought = self.params["overbought"]

        if rsi < oversold and rsi_prev >= oversold:
            return Signal(
                signal_type=SignalType.BUY,
                symbol=symbol,
                price=current["close"],
                reason=f"RSI oversold: RSI={rsi:.1f} crossed below {oversold}",
                confidence=(oversold - rsi) / oversold,
            )
        elif rsi > overbought and rsi_prev <= overbought:
            return Signal(
                signal_type=SignalType.SELL,
                symbol=symbol,
                price=current["close"],
                reason=f"RSI overbought: RSI={rsi:.1f} crossed above {overbought}",
                confidence=(rsi - overbought) / (100 - overbought),
            )

        return self._default_hold_signal(symbol=symbol, price=current["close"])

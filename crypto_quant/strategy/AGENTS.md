# STRATEGY MODULE

**Purpose:** Trading strategy implementations

## STRUCTURE

```
strategy/
├── base.py           # BaseStrategy ABC + Signal dataclass
├── ma_cross.py       # MA Crossover strategy
├── rsi.py            # RSI overbought/oversold
└── grid.py           # Grid trading strategy
```

## ADDING A STRATEGY

1. **Create file:** `strategy/my_strategy.py`
2. **Extend base:**
   ```python
   from strategy.base import BaseStrategy, Signal, SignalType
   
   class MyStrategy(BaseStrategy):
       def on_tick(self, df, portfolio):
           # Implement logic
           return Signal(SignalType.BUY, symbol, price)
   ```
3. **Register:** Update `STRATEGY_MAP` in BOTH:
   - `main.py`
   - `dashboard/common.py`

## AVAILABLE STRATEGIES

| Strategy | Class | Description |
|----------|-------|-------------|
| ma_cross | MACrossStrategy | Moving average crossover |
| rsi | RSIStrategy | RSI overbought/oversold |
| grid | GridStrategy | Grid trading |

## CONVENTIONS

- All strategies must call `super().__init__(name, params)`
- Access config via `self.params` dict
- Use `self.indicators` for computed technical indicators
- Return `Signal` or None from `on_tick()`

## ANTI-PATTERNS

- Don't mutate DataFrame passed to `on_tick()`
- Don't access exchange APIs directly from strategy
- Don't skip `STRATEGY_MAP` registration

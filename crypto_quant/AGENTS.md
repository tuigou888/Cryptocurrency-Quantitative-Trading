# CRYPTO_QUANT MODULE

**Purpose:** Core Python quantitative trading engine

## STRUCTURE

```
crypto_quant/
├── strategy/      # Trading strategies (extensible)
├── backtest/      # Event-driven backtest engine
├── exchange/      # CCXT exchange connectors
├── data/          # Market data management
├── risk/          # Risk management & position sizing
├── execution/     # Order execution logic
├── portfolio/     # Portfolio tracking
├── dashboard/     # Flask app + chart APIs
├── config/        # Configuration singleton
├── core/          # Trading engine core
├── notification/  # Alert system
└── main.py        # CLI entry point
```

## WHERE TO LOOK

| Task | File | Notes |
|------|------|-------|
| Add strategy | `strategy/base.py` → new file | Extend `BaseStrategy`, implement `on_tick()` |
| Register strategy | `main.py` + `dashboard/common.py` | Update `STRATEGY_MAP` in BOTH files |
| Run backtest | `main.py backtest` | CLI command with args |
| Connect exchange | `exchange/ccxt_connector.py` | `ExchangeFactory.create()` |
| Add chart type | `dashboard/chart_service.py` | Build function returning JSON |
| Chart API route | `dashboard/chart_api.py` | Register Flask blueprint route |

## CONVENTIONS

- Import order: stdlib → third-party → local (isort black profile)
- All strategies must implement `BaseStrategy.on_tick(df, portfolio)`
- Strategies return `Signal` objects via `self._emit_signal()`
- Exchange connectors wrap CCXT, implement `ExchangeInterface`
- Config uses env interpolation: `${ENV_KEY}` in YAML files

## ANTI-PATTERNS

- Never modify `STRATEGY_MAP` in only one location (must sync `main.py` and `dashboard/common.py`)
- Don't call CCXT directly; always use `ExchangeFactory`
- Never hardcode exchange IDs; use `config/exchanges.yaml`

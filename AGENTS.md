# PROJECT KNOWLEDGE BASE

**Generated:** 2026-05-17
**Commit:** ce99c02f
**Branch:** main

## OVERVIEW

Professional cryptocurrency quantitative trading platform. Python backend (Flask + CCXT + Pandas) with Vue 3 frontend (TypeScript + ECharts). Event-driven backtesting, live trading, risk management.

## STRUCTURE

```
.
├── crypto_quant/          # Python quantitative engine
│   ├── strategy/          # Trading strategies (base + impls)
│   ├── backtest/           # Backtest engine
│   ├── exchange/           # CCXT connectors
│   ├── dashboard/          # Flask app + chart APIs
│   ├── data/               # Data management
│   ├── risk/               # Risk management
│   ├── execution/          # Order execution
│   ├── portfolio/          # Portfolio tracking
│   ├── config/             # Settings singleton
│   ├── core/               # Trading core
│   └── notification/       # Notifications
├── frontend/               # Vue 3 + TypeScript
│   ├── src/
│   │   ├── components/     # QuantChart.vue, etc.
│   │   ├── vue/pages/      # Page components
│   │   └── shared/         # API clients, eventBus
│   └── vite.config.ts
└── tests/                  # pytest suite
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Add strategy | `crypto_quant/strategy/` | Extend `base.py`, register in `main.py` STRATEGY_MAP |
| Add chart type | `crypto_quant/dashboard/chart_service.py` + `chart_api.py` + `chartApi.ts` | 3-step: backend service → API route → frontend client |
| API endpoints | `crypto_quant/dashboard/chart_api.py` | v1 REST API for ECharts |
| Frontend components | `frontend/src/components/` | Use QuantChart.vue for charts |
| Shared utilities | `frontend/src/shared/` | chartApi.ts, eventBus.ts, sharedStore.ts |
| Exchange config | `crypto_quant/config/` | Settings singleton, exchanges.yaml |

## CODE MAP

| Symbol | Type | Location | Role |
|--------|------|----------|------|
| BaseStrategy | Class | `strategy/base.py` | Strategy base class |
| BacktestEngine | Class | `backtest/engine.py` | Event-driven backtest |
| chart_service.py | Module | `dashboard/` | JSON chart generators |
| QuantChart.vue | Component | `frontend/src/components/` | Universal ECharts wrapper |
| STRATEGY_MAP | Dict | `main.py`, `dashboard/common.py` | Strategy registry |
| Settings | Class | `config/settings.py` | Singleton config |

## CONVENTIONS

**Python:**
- Black formatting, line-length=100
- isort with black profile
- Type hints optional but encouraged
- Pre-commit hooks: black, isort, flake8, mypy

**Frontend:**
- Vue 3 Composition API (`<script setup lang="ts">`)
- Path aliases: `@`, `@components`, `@pages`, `@vue-pages`, `@shared`
- CSS variables from `styles/global.css`
- Dark financial theme (Inter + JetBrains Mono)

**Charts:**
- Backend: `chart_service.py` builder → `chart_api.py` route
- Frontend: `chartApi.ts` → `QuantChart.vue`
- v1 API returns ECharts-ready JSON
- Legacy API (`/api/*`) returns Plotly JSON

## ANTI-PATTERNS

- DO NOT use `as any` or `@ts-ignore` in TypeScript
- DO NOT modify `STRATEGY_MAP` without updating both `main.py` and `dashboard/common.py`
- DO NOT bypass `chart_service.py` for new chart types
- NEVER delete failing tests to pass CI
- NEVER commit without explicit request

## UNIQUE STYLES

- Two-API architecture (legacy + v1)
- LTTB downsampling for large datasets (>5000 points)
- Bundle API returns all charts + metrics + trades in one request
- CSS design tokens in `global.css`
- Event bus (mitt) for cross-component communication
- localStorage-backed shared store

## COMMANDS

```bash
# Backend
cd crypto_quant
pip install -r requirements.txt
python -m dashboard.app          # Flask on :8501
pytest tests/ -v --tb=short      # Run tests
python main.py backtest --strategy ma_cross --symbol BTC/USDT

# Frontend
cd frontend
npm install
npm run dev                      # Vite on :3000
npm run build
npm run test
npm run lint
npm run format
```

## NOTES

- Dev proxy: `/api` → Flask at `:8501`
- Market types: `spot` and `swap` (perpetual futures)
- Frontend tests use Vitest
- Python tests live in root `tests/` and `crypto_quant/tests/`
- See `CLAUDE.md` for detailed architecture notes

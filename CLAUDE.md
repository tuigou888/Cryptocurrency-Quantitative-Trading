# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Cryptocurrency quantitative trading platform with a Python backend (Flask + CCXT) and Vue 3 frontend (ECharts). The backend handles data fetching, backtesting, strategy execution, and chart data generation; the frontend renders charts and provides a dashboard UI.

## Development Commands

### Backend (Python)

```bash
cd crypto_quant

# Install dependencies
pip install -r requirements.txt

# Start Flask server (runs on :8501)
python -m dashboard.app

# Run all tests
pytest tests/ -v --tb=short

# Run a single test file
pytest tests/test_backtest.py -v

# Run with coverage
pytest tests/ --cov=. --cov-report=html

# CLI commands (via click)
python main.py backtest --strategy ma_cross --symbol BTC/USDT --capital 10000
python main.py trade --strategy rsi --exchange okx --dry-run
python main.py signal --strategy ma_cross --symbol BTC/USDT
python main.py status

# Lint/format (or use pre-commit)
black --line-length=100 .
isort --profile=black .
flake8 --max-line-length=100 --ignore=E501,W503
mypy --ignore-missing-imports .
```

### Frontend (Vue 3 + TypeScript)

```bash
cd frontend

# Install dependencies
npm install

# Start dev server (runs on :3000, proxies /api to :8501)
npm run dev

# Build for production
npm run build

# Run tests
npm run test

# Lint and format
npm run lint
npm run format
```

## Architecture

### Two-API Architecture

The backend serves **two API tiers** from the Flask app:

- **Legacy API** (`/api/*`) — returns Plotly JSON format as a thin compatibility adapter for external consumers; the Vue frontend uses v1
- **v1 Chart API** (`/api/v1/charts/*`) — returns standardized ECharts-ready JSON schema (used by `QuantChart.vue`)

The v1 API is the preferred path. The `chart_service.py` module converts backtest results into the standardized JSON schema, and `chart_api.py` registers these as Flask Blueprint routes. The bundle endpoint (`/api/v1/charts/bundle`) returns all charts + metrics + trades in one request.

### Frontend Data Flow

```
Python chart_service → Standardized JSON → chartApi.ts (axios) → QuantChart.vue (ECharts)
```

Frontend pages call `chartApi.ts` (v1) or `api.ts` (legacy) from the `shared/` layer. Cross-component communication uses `eventBus.ts` (mitt) and `sharedStore.ts` (localStorage-backed reactive state).

### Strategy System

Strategies are in `crypto_quant/strategy/`. Each strategy extends the base class (`base.py`) and implements `on_tick()`. Available strategies: `ma_cross` (MA Crossover), `rsi` (RSI), `grid` (Grid Trading), `macd` (MACD). The `STRATEGY_MAP` dict in `main.py` and `dashboard/common.py` registers strategy name → class mapping.

### Exchange Layer

`crypto_quant/exchange/ccxt_connector.py` wraps CCXT for multi-exchange support. `ExchangeFactory.create()` produces connectors. `config_manager.py` handles persistent exchange config. Market types: `spot` and `swap` (perpetual futures).

### Configuration

- `crypto_quant/config/settings.py` — singleton `Settings` class, loads from `config/exchanges.yaml` with env variable interpolation (`${ENV_KEY}`)
- `crypto_quant/.env` / `.env.example` — API keys and secrets
- `frontend/vite.config.ts` — dev proxy `/api` → Flask at `:8501`, path aliases (`@`, `@pages`, `@components`, `@vue-pages`, `@shared`)

### Testing

Python tests live in `tests/` (root) and `crypto_quant/tests/`. The root `tests/conftest.py` provides `sample_ohlcv_data` and `empty_df` fixtures. Frontend tests use Vitest (`frontend/vitest.config.ts`).

## Key Conventions

- Python: Black formatting with `line-length=100`, isort with `black` profile
- Frontend: Vue 3 Composition API (`<script setup lang="ts">`), TypeScript strict mode
- Charts: New chart types must implement both `chart_service.py` builder function and `chart_api.py` route; frontend consumes via `chartApi.ts` and renders in `QuantChart.vue`
- Design system: All styling uses CSS variables defined in `frontend/src/styles/global.css` (dark financial theme, Inter + JetBrains Mono fonts)
- Pre-commit hooks are configured in `.pre-commit-config.yaml` (black, isort, flake8, mypy)
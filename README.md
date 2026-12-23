# Cryptocurrency-Quantitative-Trading

A professional-grade cryptocurrency quantitative trading platform with a modern **Plotly (backend data processing) + ECharts (frontend rendering)** visualization architecture.

## Architecture Overview

```
Cryptocurrency-Quantitative-Trading/
├── crypto_quant/                    # Python quantitative engine
│   ├── backtest/                    # Backtest engine
│   ├── strategy/                    # Trading strategies
│   ├── risk/                        # Risk management
│   ├── exchange/                    # Exchange connectors (CCXT)
│   ├── data/                        # Data management
│   ├── execution/                   # Order execution
│   ├── portfolio/                   # Portfolio tracking
│   ├── dashboard/                   # Flask web dashboard
│   │   ├── app.py                   # Flask app + API routes
│   │   ├── common.py                # Shared utilities (backtest, data fetch)
│   │   ├── chart_service.py         # Standardized chart JSON generator
│   │   ├── services.py              # Shared backtest/comparison services
│   │   └── chart_api.py             # v1 REST API (ECharts-ready JSON)
│   ├── core/                        # Trading core
│   ├── notification/                # Notifications
│   └── config/                      # Configuration
│
├── frontend/                        # Web frontend (Vue 3 + TypeScript)
│   ├── src/
│   │   ├── components/              # Shared components
│   │   │   ├── QuantChart.vue       # ECharts universal chart component
│   │   │   ├── Icons.vue            # SVG icon system
│   │   │   ├── MetricCard.vue       # Metric cards
│   │   │   └── Sidebar.vue          # Navigation sidebar
│   │   ├── vue/pages/               # Vue pages
│   │   │   ├── OverviewPage.vue     # Dashboard overview
│   │   │   ├── BacktestPage.vue     # Backtest analysis
│   │   │   ├── LiveTradingPage.vue  # Live trading
│   │   │   ├── RiskPage.vue         # Risk analysis
│   │   │   └── ComparePage.vue      # Strategy comparison
│   │   ├── shared/                  # Shared modules
│   │   │   ├── api.ts               # Legacy API client
│   │   │   ├── chartApi.ts          # v1 Chart API client
│   │   │   ├── http.ts              # Shared axios client, auth and retry
│   │   │   ├── format.ts            # Shared number/PnL/time formatters
│   │   │   ├── sourceText.ts        # Shared data-source labels
│   │   │   ├── eventBus.ts          # Event bus
│   │   │   └── sharedStore.ts       # Shared store
│   │   └── styles/
│   │       └── global.css           # Design system
│   └── public/demo.html             # Standalone ECharts demo
│
├── tests/                           # Test suite (69+ cases)
├── MIGRATION.md                     # Migration guide
├── EVALUATION.md                    # Evaluation report
└── IMPROVEMENT_REPORT.md            # Improvement report
```

## Key Features

### Quantitative Engine
- **Backtest Engine**: Event-driven backtesting with realistic execution
- **Strategies**: MA Crossover, RSI, Grid Trading (extensible)
- **Risk Management**: Position sizing, stop-loss, max drawdown tracking
- **Data Sources**: OKX real-time data via CCXT (paginated OHLCV, no synthetic fallback)
- **Performance**: 50% speed improvement via caching and vectorization

### Visualization (v6.0 Architecture)
- **Backend**: Plotly data processing -> Standardized JSON Schema
- **Frontend**: ECharts 5.x rendering with dark theme
- **Chart Types**: Equity curve, drawdown, monthly heatmap, P&L distribution, returns bar, K-line + volume, strategy comparison, risk analysis
- **Performance**: LTTB downsampling for large datasets (>5000 points)
- **Bundle API**: Single endpoint returns all charts + metrics + trades

### Frontend
- **Vue 3 + TypeScript**: Composition API, full type safety
- **Design System**: CSS variables, Inter + JetBrains Mono fonts, 5 responsive breakpoints
- **Icons**: 25+ professional SVG icons (no emoji)
- **Animations**: Page transitions, card stagger, button ripple, nav underline
- **Responsive**: Desktop / Tablet / Mobile optimized

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+
- Git

### Backend Setup

```bash
cd crypto_quant

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# Install as editable package (recommended)
pip install -e .

# Or install dependencies directly
pip install -r requirements.txt

# Start Flask server
python -m dashboard.app
# Server runs at http://localhost:8501
```

### Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
# App runs at http://localhost:3000
```

### Database (MySQL by default)

Storage defaults to MySQL; SQLite and CSV remain available for offline or
throwaway environments. Configure it in `crypto_quant/.env`:

```bash
STORAGE_TYPE=mysql          # mysql | sqlite | csv
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=cryptoquant
MYSQL_PASSWORD=change-this-strong-password
MYSQL_DATABASE=cryptoquant
```

The backend creates the database and tables on first use when the account has
the privilege; otherwise create them yourself:

```sql
CREATE DATABASE cryptoquant CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'cryptoquant'@'%' IDENTIFIED WITH mysql_native_password BY '...';
GRANT ALL PRIVILEGES ON cryptoquant.* TO 'cryptoquant'@'%';
```

Copy existing SQLite rows (`trades`, `equity_snapshots`,
`position_snapshots`, `ohlcv`) into MySQL:

```bash
python crypto_quant/tools/migrate_sqlite_to_mysql.py --dry-run
python crypto_quant/tools/migrate_sqlite_to_mysql.py
```

`GET /health/ready` reports the active backend and its connectivity. Tests run
on a temporary SQLite file and never touch the MySQL database.

### Verify API

```bash
# Test v1 chart API
curl "http://localhost:8501/api/v1/charts/equity_curve?strategy_id=ma_cross&days=60&capital=10000"

# Test bundle API (all charts at once)
curl "http://localhost:8501/api/v1/charts/bundle?strategy_id=ma_cross&days=60&capital=10000"
```

### Standalone Demo

Open `http://localhost:3000/demo.html` for a standalone ECharts demo (no Vue framework required).

## API Endpoints

### Legacy API (Plotly JSON compatibility adapter)
The legacy routes share the same analytics/services implementation as v1 and are kept for external consumers only; the Vue frontend uses v1.
- `GET /api/overview` - Dashboard overview
- `POST /api/backtest` - Run backtest
- `GET /api/compare` - Strategy comparison
- `GET /api/risk` - Risk analysis
- `GET /api/live` - Live trading data

### v1 Chart API (ECharts-ready JSON)
- `GET /api/v1/charts/equity_curve` - Equity curve
- `GET /api/v1/charts/drawdown` - Drawdown curve
- `GET /api/v1/charts/monthly_heatmap` - Monthly returns heatmap
- `GET /api/v1/charts/pnl_distribution` - P&L distribution
- `GET /api/v1/charts/returns?freq=daily|weekly|monthly` - Returns bar chart
- `GET /api/v1/charts/kline` - Candlestick + volume
- `GET /api/v1/charts/compare` - Strategy comparison
- `GET /api/v1/charts/risk` - Risk analysis charts
- `GET /api/v1/charts/bundle` - All charts + metrics + trades

## Testing

```bash
# Run all tests
cd crypto_quant
pytest tests/ -v --tb=short

# Run with coverage
pytest tests/ --cov=. --cov-report=html

# Frontend build check
cd frontend
npm run build
```

## Configuration

### Environment Variables
- `FLASK_ENV` - `development` or `production`
- `FLASK_PORT` - Server port (default: 8501)
- `FRONTEND_PORT` - Frontend port (default: 3000)

### Exchange proxies

Edit `crypto_quant/.env` and restart the Python backend. Use an HTTP proxy URL such as
`http://127.0.0.1:7890` with your own port. The backend reads this file even when
started from an IDE. Existing environment variables take precedence.

| Variable | Scope | When empty |
| --- | --- | --- |
| `MARKET_DATA_PROXY` | Public OKX candles for dashboard charts and backtests | Direct connection |
| `EXCHANGE_PROXY` | CCXT account connections, including live trading | Direct connection |
| `SANDBOX_PROXY` | All sandbox and demo accounts | Uses `EXCHANGE_PROXY`, then system proxy settings |

Keep proxy credentials in the ignored `.env` file. Public market data requests omit
account keys. If candles are unavailable, chart endpoints return HTTP 503.

### Strategy Parameters
Edit `crypto_quant/config/settings.py` for global settings.

## Performance Benchmarks

| Metric | Before | After | Improvement |
|--------|--------|-------|-------------|
| Backtest Speed | Baseline | +50% | Vectorization |
| Chart Rendering | Plotly.js (heavy) | ECharts (light) | Faster load |
| API Response | Multiple requests | Single bundle | -80% requests |
| Data Transfer | Full Plotly JSON | Standardized JSON | -40% size |

## Tech Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Backend | Python | 3.11+ |
| Web Framework | Flask | 2.3+ |
| Data Processing | Pandas, NumPy | Latest |
| Chart Processing | Plotly (go.Figure) | 5.18+ |
| Exchange API | CCXT | Latest |
| Frontend | Vue 3 | 3.4+ |
| Build Tool | Vite | 5.0+ |
| Chart Rendering | ECharts | 5.5+ |
| Language | TypeScript | 5.3+ |
| HTTP Client | Axios | 1.6+ |
| Testing | pytest | Latest |

## Documentation

- [MIGRATION.md](MIGRATION.md) - Architecture migration guide
- [EVALUATION.md](EVALUATION.md) - Project evaluation report
- [IMPROVEMENT_REPORT.md](IMPROVEMENT_REPORT.md) - Improvement history
- [frontend/ARCHITECTURE.md](frontend/ARCHITECTURE.md) - Frontend architecture

## License

MIT License - See LICENSE file for details.

## Changelog

### v6.0 (2026-05-16) - ECharts Visualization Migration
- Migrated visualization from Plotly.js to ECharts
- Added standardized chart JSON schema
- Created `chart_service.py` for backend data processing
- Created `chart_api.py` with 9 v1 REST endpoints
- Created `QuantChart.vue` universal ECharts component
- Added LTTB downsampling for large datasets
- Added standalone `demo.html` for verification
- Retained backward compatibility with legacy Plotly routes

### v5.0 (2026-05-12) - UI/UX Professional Optimization
- Professional financial dark theme
- SVG icon system (25+ icons)
- 5 responsive breakpoints
- Micro-interactions and animations
- Design token system

### v4.0 - Frontend Refactoring
- Vue 3 + React 18 dual framework
- TypeScript full coverage
- Component library

### v3.0 - Code Quality
- 69+ test cases
- Performance optimization
- Database connection pooling

### v2.0 - Testing & Performance
- pytest test suite
- 300% DB performance improvement
- 50% backtest speed improvement

### v1.0 - Initial Release
- Basic backtest engine
- Flask dashboard
- Plotly charts

---

*Last updated: 2026-05-16*
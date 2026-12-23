# FRONTEND MODULE

**Purpose:** Vue 3 + TypeScript dashboard UI

## STRUCTURE

```
frontend/
├── src/
│   ├── components/       # Shared Vue components
│   │   ├── QuantChart.vue    # Universal ECharts wrapper
│   │   ├── Icons.vue           # SVG icon system
│   │   └── Sidebar.vue         # Navigation
│   ├── vue/pages/        # Page components
│   │   ├── OverviewPage.vue
│   │   ├── BacktestPage.vue
│   │   └── LiveTradingPage.vue
│   ├── shared/           # API clients & utilities
│   │   ├── chartApi.ts   # v1 Chart API client
│   │   ├── api.ts        # Legacy API client
│   │   ├── http.ts       # Shared axios client, auth and retry
│   │   ├── format.ts     # Shared number/PnL/time formatters
│   │   ├── sourceText.ts # Shared data-source labels
│   │   ├── eventBus.ts   # mitt event bus
│   │   └── sharedStore.ts # localStorage-backed store
│   └── styles/
│       └── global.css    # Design tokens & theme
└── vite.config.ts
```

## PATH ALIASES

```typescript
import X from '@components/X.vue'     // src/components
import Y from '@pages/Y.vue'          // src/pages
import Z from '@shared/chartApi'      // src/shared
```

## CHART DATA FLOW

```
Python chart_service → JSON → chartApi.ts → QuantChart.vue → ECharts
```

## ADDING A CHART

1. **Backend:** Add to `chart_service.py` + `chart_api.py`
2. **API client:** Add function in `shared/chartApi.ts`
3. **Component:** Import and use `<QuantChart :chartData="..." />`

## DESIGN SYSTEM

- CSS variables in `styles/global.css`
- Colors: `--bg-primary`, `--accent-green`, `--accent-red`
- Fonts: Inter (UI), JetBrains Mono (data)
- Dark financial theme by default

## ANTI-PATTERNS

- DO NOT use `as any` or `@ts-ignore`
- Don't use Plotly for new charts (use ECharts via QuantChart)
- Don't call API endpoints directly; use chartApi.ts

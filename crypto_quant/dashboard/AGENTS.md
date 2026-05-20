# DASHBOARD MODULE

**Purpose:** Flask web application and chart API

## STRUCTURE

```
dashboard/
├── app.py              # Flask app + legacy Plotly routes
├── chart_service.py    # ECharts JSON builders (560 lines)
├── chart_api.py        # v1 REST API routes
└── common.py           # Shared utilities + STRATEGY_MAP
```

## TWO-API ARCHITECTURE

| API | Path | Format | Usage |
|-----|------|--------|-------|
| Legacy | `/api/*` | Plotly JSON | Backward compat |
| v1 | `/api/v1/charts/*` | ECharts JSON | Preferred |

## ADDING A CHART

Three-step process:

1. **Backend builder** (`chart_service.py`):
   ```python
   def build_my_chart(result: BacktestResult) -> dict:
       return _make_response(
           chart_type="my_chart",
           title="My Chart",
           x_axis={"type": "category", "data": [...]},
           series=[{"name": "Series", "type": "bar", "data": [...]}]
       )
   ```

2. **API route** (`chart_api.py`):
   ```python
   @chart_bp.route("/my_chart")
   def my_chart():
       result = run_backtest(...)
       return jsonify(build_my_chart(result))
   ```

3. **Frontend** (`chartApi.ts`):
   ```typescript
   export async function fetchMyChart(params) {
       return apiClient.get('/v1/charts/my_chart', { params })
   }
   ```

## KEY ENDPOINTS

| Endpoint | Purpose |
|----------|---------|
| `/api/v1/charts/bundle` | All charts + metrics + trades |
| `/api/v1/charts/equity_curve` | Equity curve |
| `/api/v1/charts/drawdown` | Drawdown curve |
| `/api/v1/charts/returns` | Returns bar chart |

## ANTI-PATTERNS

- Don't return raw Plotly figures in v1 API
- Don't bypass `chart_service.py` for new chart types
- Don't forget to add to bundle endpoint

/**
 * Shared TypeScript types for the frontend application.
 * Eliminates all `as any` and `: any` usage across the codebase.
 */

// ==================== Bundle API Types ====================

export interface MetricData {
  total_return_pct: number
  final_capital: number
  win_rate: number
  sharpe_ratio: number
  max_drawdown_pct: number
  profit_factor: number
  total_trades: number
  initial_capital: number
}

export interface TradeData {
  id: number | string
  entry_time: string
  exit_time: string
  symbol: string
  side: 'long' | 'short'
  entry_price: number
  exit_price: number
  amount: number
  pnl: number
  pnl_pct: number
  commission: number
}

export interface BundleResponse {
  metrics: MetricData
  trades: TradeData[]
  equity_curve: ChartData | null
  drawdown: ChartData | null
  monthly_heatmap: ChartData | null
  pnl_distribution: ChartData | null
  returns: ChartData | null
  kline: ChartData | null
}

// ==================== Chart Data Types ====================

export interface ChartAxisData {
  type: string
  data: unknown[]
}

export interface ChartSeries {
  name: string
  type?: string
  data: unknown[]
  smooth?: boolean
  lineStyle?: Record<string, unknown>
  areaStyle?: Record<string, unknown>
  xAxisData?: unknown[]
  yAxisData?: unknown[]
  _colors?: string[]
  itemStyle?: Record<string, unknown>
  label?: Record<string, unknown>
  markLine?: Record<string, unknown>
}

export interface ChartAnnotation {
  type: string
  [key: string]: unknown
}

export interface ChartData {
  chart_type: string
  title: string
  subtitle: string
  x_axis: ChartAxisData
  series: ChartSeries[]
  annotations: ChartAnnotation[]
}

// ==================== Compare API Types ====================

export interface CompareStrategy {
  id: string
  name: string
  total_return_pct: number
  sharpe_ratio: number
  max_drawdown_pct: number
  win_rate: number
  profit_factor: number
  total_trades: number
}

export interface CompareResponse {
  compare_list: CompareStrategy[]
  return_bar: ChartData | null
  sharpe_bar: ChartData | null
  equity_lines: ChartData | null
  winrate_bar: ChartData | null
  mdd_bar: ChartData | null
}

// ==================== Risk API Types ====================

export interface RiskSummary {
  var_95: number
  cvar_95: number
  volatility: number
  max_drawdown_pct: number
}

export interface RiskMetric {
  metric: string
  value: string | number
}

export interface RiskResponse {
  summary: RiskSummary
  risk_metrics: RiskMetric[]
  drawdown_chart: ChartData | null
  rolling_sharpe_chart: ChartData | null
  return_dist_chart: ChartData | null
}

// ==================== API Response Types ====================

export interface ApiResponse<T = unknown> {
  code: number
  data: T
  message: string
}

// ==================== Exchange Types ====================

export interface ExchangeConfig {
  id: string
  name: string
  exchange_id: string
  status: 'connected' | 'disconnected'
  api_key: string
  secret: string
  sandbox?: boolean
}

export interface ExchangeCreateData {
  name: string
  exchange_id: string
  api_key: string
  secret: string
}

// ==================== Sandbox Types ====================

export interface SandboxBalance {
  asset: string
  free: number
  locked: number
  total: number
}

export interface SandboxOrder {
  id: string
  timestamp: string
  symbol: string
  side: string
  price: number
  amount: number
  status: string
}

export interface SandboxPosition {
  symbol: string
  side: string
  amount: number
  entry_price: number
  current_price: number
  pnl: number
}

export interface OrderData {
  symbol: string
  side: string
  price?: string | number
  amount: string | number
  config_id: string
}

// ==================== Backtest Types ====================

export interface BacktestParams {
  strategy: string
  symbol: string
  days: number
  capital: number
  commission: number
  slippage: number
  params: Record<string, unknown>
}

// ==================== System Config Types ====================

export interface SystemConfigData {
  [key: string]: unknown
}

// ==================== Plotly Window Declaration ====================

declare global {
  interface Window {
    Plotly: {
      newPlot: (el: HTMLElement, data: unknown[], layout: unknown, config?: unknown) => Promise<void>
      react: (el: HTMLElement, data: unknown[], layout: unknown, config?: unknown) => Promise<void>
      purge: (el: HTMLElement) => void
    }
  }
}

export {}

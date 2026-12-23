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
  profit_factor: number | null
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

export interface DataSourceMeta {
  type: 'market' | 'account' | string
  exchange?: string
  exchange_name?: string
  symbol?: string
  timeframe?: string
  bars?: number
  start?: string
  end?: string
  fetched_at?: string
  config_id?: string
  config_name?: string
  snapshots?: number
  note?: string
}

export interface BundleResponse {
  metrics: MetricData & { total_fees?: number }
  trades: TradeData[]
  equity_curve: ChartData | null
  drawdown: ChartData | null
  monthly_heatmap: ChartData | null
  pnl_distribution: ChartData | null
  returns: ChartData | null
  kline: ChartData | null
  source?: DataSourceMeta
}

// ==================== Chart Data Types ====================

type AxisValue = string | number

export interface ChartAxisData {
  type: string
  data: AxisValue[]
}

export interface ChartSeries<T = number> {
  name: string
  type?: string
  data: T[]
  smooth?: boolean
  lineStyle?: import('echarts').LineSeriesOption['lineStyle']
  areaStyle?: Record<string, unknown>
  xAxisData?: AxisValue[]
  yAxisData?: AxisValue[]
  _colors?: string[]
  itemStyle?: { color?: string; [key: string]: unknown }
  label?: Record<string, unknown>
  markLine?: import('echarts').LineSeriesOption['markLine']
}

export interface ChartAnnotation {
  type: string
  min?: number
  max?: number
  inRange?: { color?: string[] }
  [key: string]: unknown
}

interface ChartBase {
  title: string
  subtitle: string
  x_axis: ChartAxisData
  annotations: ChartAnnotation[]
  source?: DataSourceMeta
}

export interface NumericChartData extends ChartBase {
  chart_type:
    | 'equity_curve' | 'drawdown' | 'pnl_distribution' | 'rolling_sharpe' | 'return_distribution'
    | 'daily_returns' | 'weekly_returns' | 'monthly_returns'
    | 'compare_return' | 'compare_sharpe' | 'compare_winrate' | 'compare_maxdd' | 'compare_equity'
  series: ChartSeries[]
}

export interface HeatmapChartData extends ChartBase {
  chart_type: 'monthly_heatmap'
  series: ChartSeries<{ x: AxisValue; y: AxisValue; value: number }>[]
  insufficient_data?: boolean
  snapshot?: AccountSnapshotSummary
}

export interface KlineChartData extends ChartBase {
  chart_type: 'kline'
  series: [] | [ChartSeries<[number, number, number, number]>, ChartSeries]
}

export type ChartData = NumericChartData | HeatmapChartData | KlineChartData

// ==================== Compare API Types ====================

export interface CompareStrategy {
  id: string
  name: string
  total_return_pct: number
  sharpe_ratio: number
  max_drawdown_pct: number
  win_rate: number
  profit_factor: number | null
  total_trades: number
}

export interface CompareResponse {
  compare_list: CompareStrategy[]
  return_bar: ChartData | null
  sharpe_bar: ChartData | null
  equity_lines: ChartData | null
  winrate_bar: ChartData | null
  mdd_bar: ChartData | null
  source?: DataSourceMeta
}

// ==================== Risk API Types ====================

export interface RiskSummary {
  var_95: number
  cvar_95: number
  volatility: number
  max_drawdown_pct: number
  period_label?: string
}

export interface RiskMetric {
  metric: string
  value: string | number
}

export interface AccountSnapshotSummary {
  total_equity: number
  available_balance: number
  initial_equity: number
  total_pnl: number
  total_return_pct: number
  unrealized_pnl: number
  realized_pnl: number
  today_pnl: number
  win_rate: number
  closed_trades: number
  total_trades: number
}

export interface RiskResponse {
  summary: RiskSummary
  risk_metrics: RiskMetric[]
  equity_chart?: ChartData | null
  drawdown_chart: ChartData | null
  rolling_sharpe_chart: ChartData | null
  return_dist_chart: ChartData | null
  source?: DataSourceMeta
  insufficient_data?: boolean
  snapshot?: AccountSnapshotSummary
}

// ==================== API Response Types ====================

export interface ApiResponse<T = unknown> {
  code: number
  data: T
  message: string
}

// ==================== Exchange Types ====================

export type MarginMode = 'cross' | 'isolated'
export type PositionMode = 'net' | 'hedge'
export type DefaultOrderType = 'market' | 'limit'

export interface ExchangeConfig {
  id: string
  name: string
  exchange_id: string
  status?: 'connected' | 'disconnected' | 'checking' | 'unknown'
  api_key: string
  secret: string
  password?: string
  has_api_key?: boolean
  has_secret?: boolean
  has_password?: boolean
  sandbox?: boolean
  market_type?: string
  leverage?: number
  margin_mode?: MarginMode
  position_mode?: PositionMode
  default_order_type?: DefaultOrderType
  last_message?: string
  last_tested_at?: string
}

export interface ExchangeCreateData {
  id: string
  sandbox: boolean
  password?: string
  market_type: string
  name: string
  exchange_id: string
  api_key: string
  secret: string
  leverage?: number
  margin_mode?: MarginMode
  position_mode?: PositionMode
  default_order_type?: DefaultOrderType
}

// ==================== Sandbox Types ====================

export interface SandboxBalance {
  currency: string
  free: number
  used: number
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
  size: number
  entry_price: number
  mark_price: number
  unrealized_pnl: number
}

export interface OrderData {
  symbol: string
  side: string
  type: "market" | "limit"
  price?: number
  amount: number
  config_id: string
}

// ==================== Auto Trading Types ====================

export interface TradingStrategyInfo {
  id: string
  name: string
  params: Record<string, number>
}

export interface TradingStartData {
  config_id: string
  strategy: string
  symbol: string
  timeframe: string
  dry_run: boolean
  params: Record<string, number>
}

export interface TradingTrade {
  id: string
  /** Exchange order id for exchange-sourced fills; lets rows link to positions. */
  order_id?: string | null
  time: string
  side: string
  symbol: string
  /** Exchange or config source, present on persisted history records. */
  exchange?: string
  price: number
  /** Filled quantity in the base asset (e.g. BTC), not exchange contracts. */
  amount: number
  /** Exchange order units (contracts) for derivatives; null for spot. */
  contracts?: number | null
  cost?: number
  status: string
  reason: string
  config_id?: string | null
  /** Execution mode: dry_run (local simulation), sandbox or live. */
  mode?: string | null
  /** open = position-increasing fill, close = position-reducing fill. */
  action?: 'open' | 'close' | null
  /** Realized net PnL (after fees) attached to a closing trade row. */
  pnl?: number | null
  pnl_pct?: number | null
  /** Fee charged for this fill (closing fills include matched entry fee). */
  fee?: number | null
}

export interface TradingHistoryData {
  trades: TradingTrade[]
  total: number
}

export interface TradingStatusData {
  running: boolean
  dry_run?: boolean | null
  sandbox?: boolean | null
  config_id?: string | null
  config_name?: string | null
  exchange?: string | null
  symbol?: string | null
  timeframe?: string | null
  strategy_id?: string | null
  strategy?: {
    name: string
    params: Record<string, unknown>
    position_side?: string | null
    position_size?: number
  } | null
  risk?: {
    current_equity?: number
    peak_equity?: number
    daily_pnl?: number
    open_orders?: number
    drawdown?: number
  } | null
  account?: {
    total_equity?: number
    available_balance?: number
    initial_equity?: number
    unrealized_pnl?: number
    position_value?: number
  } | null
  leverage?: number | null
  margin_mode?: MarginMode | null
  position_mode?: PositionMode | null
  default_order_type?: DefaultOrderType | null
  position?: {
    side?: string | null
    size?: number
    entry_price?: number
    mark_price?: number
    unrealized_pnl?: number
    unrealized_pnl_pct?: number
    position_value?: number
    leverage?: number
    order_id?: string | null
    opened_at?: string | null
  }
  open_orders?: number
  trade_history_count?: number
  trades?: TradingTrade[]
  started_at?: string | null
  last_price?: number | null
  last_signal?: string | null
  last_tick_at?: string | null
  error?: string | null
}

// ==================== Dashboard Summary Types ====================

export interface DashboardAccount {
  total_equity: number
  available_balance: number
  initial_equity: number
  total_return_pct: number
  today_pnl: number
  today_return_pct: number
  unrealized_pnl: number
  position_value: number
  position_ratio: number
  open_orders: number
}

export interface DashboardMetrics {
  win_rate: number
  max_drawdown_pct: number
  sharpe_ratio: number | null
  total_trades: number
  closed_trades: number
  realized_pnl: number
  fees?: number
}

export interface DashboardPosition {
  symbol: string
  side: string | null
  size: number
  entry_price: number
  mark_price: number
  unrealized_pnl: number
  unrealized_pnl_pct: number
  position_value: number
  allocation_pct: number
  leverage: number
  order_id?: string | null
  opened_at?: string | null
}

export interface DashboardSummary {
  has_data: boolean
  running: boolean
  config_id: string | null
  config_name: string | null
  exchange: string | null
  strategy_id: string | null
  strategy: {
    name: string
    params: Record<string, unknown>
  } | null
  symbol: string | null
  timeframe: string | null
  dry_run: boolean | null
  sandbox: boolean | null
  started_at: string | null
  last_price: number | null
  last_signal: string | null
  last_tick_at: string | null
  error: string | null
  account: DashboardAccount
  metrics: DashboardMetrics
  positions: DashboardPosition[]
  equity_curve: ChartData | null
  drawdown: ChartData | null
  trades: TradingTrade[]
  updated_at: string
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

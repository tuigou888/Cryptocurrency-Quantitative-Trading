import axios from 'axios'
import { token } from './api'

const apiClient = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
})

apiClient.interceptors.request.use(config => {
  if (token.value) config.headers.Authorization = 'Bearer ' + token.value
  return config
})

// Retry a transient connection failure once, without re-running response interceptors.
apiClient.interceptors.response.use(undefined, async (error: unknown) => {
  if (!axios.isAxiosError(error)) throw error
  const config = error.config
  const status = error.response?.status
  if (
    !config || config.method !== 'get' || config.signal?.aborted || axios.isCancel(error) ||
    error.code === 'ECONNABORTED' || (status && ![502, 504].includes(status))
  ) throw error
  await new Promise(resolve => setTimeout(resolve, 1000))
  return axios.request(config)
})

apiClient.interceptors.response.use(
  response => {
    const body = response.data
    if (body?.code !== 0 || !body.data || typeof body.data !== 'object') {
      throw new Error('图表数据格式异常，请检查后端响应。')
    }
    return body
  },
  (error: unknown) => {
    if (!axios.isAxiosError(error) || axios.isCancel(error)) throw error
    const data = error.response?.data as { error?: unknown; message?: unknown; field?: unknown } | undefined
    const message = data?.error
    if (typeof message === 'string') {
      const field = typeof data?.field === 'string' ? data.field : ''
      const fieldLabels: Record<string, string> = {
        days: '天数', capital: '资金', strategy: '策略', strategy_id: '策略',
        commission: '手续费', slippage: '滑点', freq: '频率', time: '时间',
        fast_period: '快线周期', slow_period: '慢线周期', period: '周期',
        oversold: '超卖阈值', overbought: '超买阈值', grid_num: '网格数量',
        grid_range_pct: '价格范围', signal_period: '信号周期', symbol: '交易对',
        timeframe: 'K 线周期', downsample: '降采样点数',
      }
      const prefix = field && fieldLabels[field] ? `${fieldLabels[field]}：` : ''
      throw new Error(prefix + message)
    }
    if (error.response) throw new Error(`图表服务返回 HTTP ${error.response.status}，请稍后重试。`)
    if (error.code === 'ECONNABORTED') throw new Error('行情请求超时，请检查后端网络和代理配置。')
    throw new Error('无法连接图表服务，请检查后端是否运行。')
  },
)

export const chartApi = {
  getEquityCurve: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
    downsample?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/equity_curve', { params, signal }),

  getDrawdown: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/drawdown', { params, signal }),

  getMonthlyHeatmap: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
    params?: string
  }, signal?: AbortSignal) => apiClient.get('/charts/monthly_heatmap', { params, signal }),

  getAccountMonthly: (params?: {
    config_id?: string
    days?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/account_monthly', { params, signal }),

  getAccountRisk: (params?: {
    config_id?: string
    days?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/account_risk', { params, signal }),

  getPnlDistribution: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/pnl_distribution', { params, signal }),

  getReturns: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
    freq?: 'daily' | 'weekly' | 'monthly'
  }, signal?: AbortSignal) => apiClient.get('/charts/returns', { params, signal }),

  getKline: (params?: {
    days?: number
    symbol?: string
    timeframe?: string
  }, signal?: AbortSignal) => apiClient.get('/charts/kline', { params, signal }),

  getCompare: (params?: {
    days?: number
    capital?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/compare', { params, signal }),

  getRisk: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
    params?: string
  }, signal?: AbortSignal) => apiClient.get('/charts/risk', { params, signal }),

  getBundle: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
    params?: string
  }, signal?: AbortSignal) => apiClient.get('/charts/bundle', { params, signal }),
}

export default chartApi
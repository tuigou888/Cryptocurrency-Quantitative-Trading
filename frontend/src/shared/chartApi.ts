import axios from 'axios'
import type { AxiosError, InternalAxiosRequestConfig } from 'axios'

const apiClient = axios.create({
  baseURL: '/api/v1',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
})

// 请求拦截器 - 初始化重试计数器
apiClient.interceptors.request.use(
  (config) => {
    (config as InternalAxiosRequestConfig & { __retryCount?: number }).__retryCount = 0
    return config
  },
  (error) => Promise.reject(error),
)

// 响应拦截器 - 重试逻辑 (先注册，后执行)
const MAX_RETRIES = 3
const RETRY_DELAY_BASE = 1000 // ms

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as InternalAxiosRequestConfig & { __retryCount?: number }
    if (!config) return Promise.reject(error)

    // Only retry GET/HEAD requests
    if (config.method !== 'get' && config.method !== 'head') {
      return Promise.reject(error)
    }

    // Only retry on 5xx or network errors (no response = network error)
    const status = error.response?.status
    if (status && (status < 500 || status >= 600)) {
      return Promise.reject(error)
    }

    config.__retryCount = (config.__retryCount ?? 0) + 1
    if (config.__retryCount > MAX_RETRIES) {
      config.__retryCount = 0
      return Promise.reject(error)
    }

    const delay = RETRY_DELAY_BASE * Math.pow(2, config.__retryCount - 1)
    console.warn(`[ChartAPI] Request failed, retrying (${config.__retryCount}/${MAX_RETRIES})...`)
    await new Promise(resolve => setTimeout(resolve, delay))

    return apiClient(config)
  },
)

// 响应拦截器 - 数据转换 (后注册，先执行)
apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    console.error('[ChartAPI] 响应错误:', error.response?.data || error.message)
    return Promise.reject(error.response?.data || { error: error.message })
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
  }, signal?: AbortSignal) => apiClient.get('/charts/monthly_heatmap', { params, signal }),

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
  }, signal?: AbortSignal) => apiClient.get('/charts/risk', { params, signal }),

  getBundle: (params?: {
    strategy_id?: string
    days?: number
    capital?: number
  }, signal?: AbortSignal) => apiClient.get('/charts/bundle', { params, signal }),
}

export default chartApi
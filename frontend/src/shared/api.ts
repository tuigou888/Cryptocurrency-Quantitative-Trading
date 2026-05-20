import axios from 'axios';
import type { BacktestParams, ExchangeCreateData, OrderData, SystemConfigData } from './types';
import type { AxiosError, InternalAxiosRequestConfig } from 'axios';

const apiClient = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// 请求拦截器
apiClient.interceptors.request.use(
  (config) => {
    console.log(`[API] ${config.method?.toUpperCase()} ${config.url}`);
    // Initialize retry counter on config for per-request tracking
    (config as InternalAxiosRequestConfig & { __retryCount?: number }).__retryCount = 0;
    return config;
  },
  (error) => {
    console.error('[API] Request error:', error);
    return Promise.reject(error);
  }
);

// 响应拦截器 - 重试逻辑 (先注册，后执行)
const MAX_RETRIES = 3;
const RETRY_DELAY_BASE = 1000; // ms

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as InternalAxiosRequestConfig & { __retryCount?: number };
    if (!config) return Promise.reject(error);

    // Only retry GET/HEAD requests
    if (config.method !== 'get' && config.method !== 'head') {
      return Promise.reject(error);
    }

    // Only retry on 5xx or network errors (no response = network error)
    const status = error.response?.status;
    if (status && (status < 500 || status >= 600)) {
      return Promise.reject(error);
    }

    config.__retryCount = (config.__retryCount ?? 0) + 1;
    if (config.__retryCount > MAX_RETRIES) {
      config.__retryCount = 0;
      return Promise.reject(error);
    }

    const delay = RETRY_DELAY_BASE * Math.pow(2, config.__retryCount - 1);
    console.warn(`[API] Request failed, retrying (${config.__retryCount}/${MAX_RETRIES})...`);
    await new Promise(resolve => setTimeout(resolve, delay));

    return apiClient(config);
  }
);

// 响应拦截器 - 数据转换 (后注册，先执行)
apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    console.error('[API] Response error:', error.response?.data || error.message);
    return Promise.reject(error.response?.data || { error: error.message });
  }
);

// ==================== 概览 API ====================
export const overviewApi = {
  getOverview: (signal?: AbortSignal) => apiClient.get('/overview', { signal }),
};

// ==================== 回测 API ====================
export const backtestApi = {
  runBacktest: (params: BacktestParams, signal?: AbortSignal) => apiClient.post('/backtest', params, { signal }),
};

// ==================== 策略对比 API ====================
export const compareApi = {
  getComparison: (signal?: AbortSignal) => apiClient.get('/compare', { signal }),
};

// ==================== 风险分析 API ====================
export const riskApi = {
  getRiskAnalysis: (signal?: AbortSignal) => apiClient.get('/risk', { signal }),
};

// ==================== 实时交易 API ====================
export const liveApi = {
  getLiveData: (strategy: string, signal?: AbortSignal) => apiClient.get(`/live?strategy=${strategy}`, { signal }),
};

// ==================== 交易所配置 API ====================
export const exchangeApi = {
  listExchanges: (signal?: AbortSignal) => apiClient.get('/exchanges', { signal }),
  getSupported: (signal?: AbortSignal) => apiClient.get('/exchanges/supported', { signal }),
  getExchange: (id: string, signal?: AbortSignal) => apiClient.get(`/exchanges/${id}`, { signal }),
  createExchange: (data: ExchangeCreateData, signal?: AbortSignal) => apiClient.post('/exchanges', data, { signal }),
  updateExchange: (id: string, data: ExchangeCreateData, signal?: AbortSignal) => apiClient.put(`/exchanges/${id}`, data, { signal }),
  deleteExchange: (id: string, signal?: AbortSignal) => apiClient.delete(`/exchanges/${id}`, { signal }),
  testConnection: (id: string, signal?: AbortSignal) => apiClient.get(`/exchanges/${id}/test`, { signal }),
};

// ==================== 虚拟盘 API ====================
export const sandboxApi = {
  getBalance: (configId: string, signal?: AbortSignal) => apiClient.get(`/sandbox/balance?config_id=${configId}`, { signal }),
  placeOrder: (data: OrderData, signal?: AbortSignal) => apiClient.post('/sandbox/order', data, { signal }),
  getOrders: (configId: string, symbol?: string, signal?: AbortSignal) =>
    apiClient.get(`/sandbox/orders?config_id=${configId}${symbol ? `&symbol=${symbol}` : ''}`, { signal }),
  cancelAllOrders: (configId: string, signal?: AbortSignal) => apiClient.post('/sandbox/orders/cancel', { config_id: configId }, { signal }),
  getPositions: (configId: string, signal?: AbortSignal) => apiClient.get(`/sandbox/positions?config_id=${configId}`, { signal }),
};

// ==================== 系统配置 API ====================
export const configApi = {
  getSystemConfig: (signal?: AbortSignal) => apiClient.get('/config', { signal }),
  updateSystemConfig: (data: SystemConfigData, signal?: AbortSignal) => apiClient.post('/config', data, { signal }),
};

export default {
  overview: overviewApi,
  backtest: backtestApi,
  compare: compareApi,
  risk: riskApi,
  live: liveApi,
  exchange: exchangeApi,
  sandbox: sandboxApi,
  config: configApi,
};

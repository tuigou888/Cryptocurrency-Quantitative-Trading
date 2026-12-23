import { ref } from 'vue';
import axios from 'axios';
import type { ExchangeConfig, SandboxBalance, SandboxOrder, SandboxPosition, BacktestParams, ExchangeCreateData, OrderData, SystemConfigData, TradingStrategyInfo, TradingStatusData, TradingStartData, TradingHistoryData, DashboardSummary } from './types';
import type { AxiosError } from 'axios';

const apiClient = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

const TOKEN_STORAGE_KEY = 'cryptoquant-auth-token';

function readStoredToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

function storeToken(value: string) {
  try {
    if (value) sessionStorage.setItem(TOKEN_STORAGE_KEY, value);
    else sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    /* sessionStorage may be unavailable */
  }
}

export const token = ref(readStoredToken());

export async function login(password: string) {
  const result = await apiClient.post<unknown, { token: string }>('/auth/login', {
    username: 'admin', password,
  });
  token.value = result.token;
  storeToken(result.token);
}

export function logout() {
  token.value = '';
  storeToken('');
}

apiClient.interceptors.request.use(config => {
  if (token.value) config.headers.Authorization = 'Bearer ' + token.value;
  return config;
});

// 响应拦截器 - 重试逻辑 (先注册，后执行)
const MAX_RETRIES = 3;
const RETRY_DELAY_BASE = 1000; // ms

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config;
    if (!config) return Promise.reject(error);

    // Only retry GET/HEAD requests
    if (config.method !== 'get' && config.method !== 'head') {
      return Promise.reject(error);
    }

    let lastError: unknown = error;
    for (let attempt = 0; attempt < MAX_RETRIES; attempt++) {
      if (!axios.isAxiosError(lastError) || config.signal?.aborted) break;
      const status = lastError.response?.status;
      if (status && status < 500) break;
      await new Promise(resolve => setTimeout(resolve, RETRY_DELAY_BASE * 2 ** attempt));
      try {
        return await axios.request(config);
      } catch (retryError) {
        lastError = retryError;
      }
    }
    throw lastError;
  }
);

// 响应拦截器 - 数据转换 (后注册，先执行)
apiClient.interceptors.response.use(
  (response) => {
    const data = response.data;
    // Only explicit success=false marks an API failure. Some endpoints return
    // a status payload with a runtime `error` field (e.g. dashboard summary,
    // trading status) that must not be treated as a failed request.
    if (data?.success === false) return Promise.reject(data);
    return data;
  },
  (error) => {
    if (error.response?.status === 401) { token.value = ''; storeToken(''); }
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
  listExchanges: (signal?: AbortSignal) => apiClient.get<unknown, ExchangeConfig[]>('/exchanges', { signal }),
  getSupported: (signal?: AbortSignal) => apiClient.get('/exchanges/supported', { signal }),
  getExchange: (id: string, signal?: AbortSignal) => apiClient.get(`/exchanges/${id}`, { signal }),
  createExchange: (data: ExchangeCreateData, signal?: AbortSignal) => apiClient.post('/exchanges', data, { signal }),
  updateExchange: (id: string, data: ExchangeCreateData, signal?: AbortSignal) => apiClient.put(`/exchanges/${id}`, data, { signal }),
  deleteExchange: (id: string, signal?: AbortSignal) => apiClient.delete(`/exchanges/${id}`, { signal }),
  testConnection: (id: string, signal?: AbortSignal) => apiClient.get(`/exchanges/${id}/test`, { signal }),
};

// ==================== 虚拟盘 API ====================
export const sandboxApi = {
  getBalance: (config_id: string, signal?: AbortSignal) =>
    apiClient.get<unknown, { balances: SandboxBalance[] }>('/sandbox/balance', { params: { config_id }, signal }),
  placeOrder: (data: OrderData, signal?: AbortSignal) =>
    apiClient.post<unknown, { order_id: string }>('/sandbox/order', data, { signal }),
  getOrders: (config_id: string, symbol: string, signal?: AbortSignal) =>
    apiClient.get<unknown, { orders: SandboxOrder[] }>('/sandbox/orders', { params: { config_id, symbol }, signal }),
  cancelAllOrders: (config_id: string, symbol: string, signal?: AbortSignal) =>
    apiClient.post<unknown, { canceled: number }>('/sandbox/orders/cancel', { config_id, symbol }, { signal }),
  getPositions: (config_id: string, signal?: AbortSignal) =>
    apiClient.get<unknown, { positions: SandboxPosition[] }>('/sandbox/positions', { params: { config_id }, signal }),
};

// ==================== 仪表盘汇总 API ====================
export const dashboardApi = {
  getSummary: (signal?: AbortSignal) =>
    apiClient.get<unknown, DashboardSummary>('/dashboard/summary', { signal }),
};

// ==================== 自动交易控制 API ====================
export const tradingApi = {
  getStatus: (signal?: AbortSignal) =>
    apiClient.get<unknown, TradingStatusData>('/trading/status', { signal }),
  getHistory: (params?: { limit?: number; offset?: number }, signal?: AbortSignal) =>
    apiClient.get<unknown, TradingHistoryData>('/trading/history', { params, signal }),
  getStrategies: (signal?: AbortSignal) =>
    apiClient.get<unknown, TradingStrategyInfo[]>('/trading/strategies', { signal }),
  start: (data: TradingStartData, signal?: AbortSignal) =>
    apiClient.post<unknown, TradingStatusData>('/trading/start', data, { signal }),
  stop: (signal?: AbortSignal) =>
    apiClient.post<unknown, TradingStatusData>('/trading/stop', {}, { signal }),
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
  trading: tradingApi,
  dashboard: dashboardApi,
  config: configApi,
};

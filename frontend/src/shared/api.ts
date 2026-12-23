import { createHttpClient, storeToken, token } from './http';
import type { ExchangeConfig, SandboxBalance, SandboxOrder, SandboxPosition, ExchangeCreateData, OrderData, TradingStrategyInfo, TradingStatusData, TradingStartData, TradingHistoryData, DashboardSummary } from './types';

export { token } from './http';

const apiClient = createHttpClient('/api', {
  maxRetries: 3,
  delayMs: attempt => 1000 * 2 ** attempt,
  shouldRetry: (error, config) => {
    // Only retry GET/HEAD requests on network or 5xx errors.
    if (config.method !== 'get' && config.method !== 'head') return false;
    const status = error.response?.status;
    return !status || status >= 500;
  },
});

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

// 响应拦截器 - 数据转换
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

export default {
  exchange: exchangeApi,
  sandbox: sandboxApi,
  trading: tradingApi,
  dashboard: dashboardApi,
};

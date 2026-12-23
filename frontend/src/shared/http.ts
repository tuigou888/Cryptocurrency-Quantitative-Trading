import { ref } from 'vue';
import axios from 'axios';
import type { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios';

const TOKEN_STORAGE_KEY = 'cryptoquant-auth-token';

function readStoredToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function storeToken(value: string) {
  try {
    if (value) sessionStorage.setItem(TOKEN_STORAGE_KEY, value);
    else sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    /* sessionStorage may be unavailable */
  }
}

export const token = ref(readStoredToken());

export interface RetryPolicy {
  maxRetries: number;
  delayMs: (attempt: number) => number;
  shouldRetry: (error: AxiosError, config: InternalAxiosRequestConfig) => boolean;
}

export function createHttpClient(baseURL: string, retry: RetryPolicy): AxiosInstance {
  const client = axios.create({
    baseURL,
    timeout: 30000,
    headers: {
      'Content-Type': 'application/json',
    },
  });

  client.interceptors.request.use(config => {
    if (token.value) config.headers.Authorization = 'Bearer ' + token.value;
    return config;
  });

  // Retry transient GET failures before any response-envelope transform runs.
  client.interceptors.response.use(undefined, async (error: AxiosError) => {
    if (!axios.isAxiosError(error)) return Promise.reject(error);
    const config = error.config;
    if (!config || !retry.shouldRetry(error, config)) return Promise.reject(error);

    let lastError: unknown = error;
    for (let attempt = 0; attempt < retry.maxRetries; attempt++) {
      if (config.signal?.aborted) break;
      await new Promise(resolve => setTimeout(resolve, retry.delayMs(attempt)));
      try {
        return await axios.request(config);
      } catch (retryError) {
        lastError = retryError;
        if (!axios.isAxiosError(retryError)) break;
        if (!retry.shouldRetry(retryError, retryError.config ?? config)) break;
      }
    }
    throw lastError;
  });

  return client;
}

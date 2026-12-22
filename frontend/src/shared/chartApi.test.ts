import axios, { AxiosError } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'

const original = axios.defaults.adapter
afterEach(() => {
  axios.defaults.adapter = original
  vi.useRealTimers()
  vi.resetModules()
})

it('keeps the chart envelope intact after a network retry', async () => {
  vi.useFakeTimers()
  let calls = 0
  axios.defaults.adapter = async config => {
    if (!calls++) throw new AxiosError('offline', 'ERR_NETWORK', config)
    return { data: { code: 0, data: { series: [] } }, status: 200, statusText: 'OK', headers: {}, config }
  }
  const { chartApi } = await import('./chartApi')
  const response = chartApi.getRisk()
  await vi.advanceTimersByTimeAsync(2000)
  expect((await response).data).toEqual({ series: [] })
  expect(calls).toBe(2)
})

it('rejects malformed chart payloads with a readable error', async () => {
  axios.defaults.adapter = async config => ({
    data: '{"data":NaN}', status: 200, statusText: 'OK', headers: {}, config,
  })
  const { chartApi } = await import('./chartApi')
  await expect(chartApi.getCompare()).rejects.toThrow('数据格式')
})

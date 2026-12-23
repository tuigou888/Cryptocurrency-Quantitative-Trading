import axios, { AxiosError } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'

const original = axios.defaults.adapter
afterEach(() => {
  axios.defaults.adapter = original
  vi.resetModules()
})

it('resolves status payloads that carry an error field', async () => {
  axios.defaults.adapter = async config => ({
    data: {
      has_data: true,
      running: true,
      error: '无法获取行情数据，请检查交易对与网络连接',
    },
    status: 200,
    statusText: 'OK',
    headers: {},
    config,
  })
  const { dashboardApi } = await import('./api')
  const result = await dashboardApi.getSummary()
  expect(result).toMatchObject({ has_data: true, running: true })
  expect(result.error).toContain('行情')
})

it('still rejects explicit success=false responses', async () => {
  axios.defaults.adapter = async config => ({
    data: { success: false, error: '操作失败' },
    status: 200,
    statusText: 'OK',
    headers: {},
    config,
  })
  const { exchangeApi } = await import('./api')
  await expect(exchangeApi.listExchanges()).rejects.toMatchObject({
    success: false,
    error: '操作失败',
  })
})

it('maps HTTP error responses to the server error payload', async () => {
  axios.defaults.adapter = async config => {
    throw new AxiosError('bad request', 'ERR_BAD_REQUEST', config, undefined, {
      data: { error: '配置不存在' },
      status: 404,
      statusText: 'Not Found',
      headers: {},
      config,
    })
  }
  const { exchangeApi } = await import('./api')
  await expect(exchangeApi.listExchanges()).rejects.toMatchObject({
    error: '配置不存在',
  })
})

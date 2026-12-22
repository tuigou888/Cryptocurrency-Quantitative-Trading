import { describe, expect, it } from 'vitest'
import { transformEquityCurve, transformHeatmap, transformKline } from './index'

const base = {
  title: '',
  subtitle: '',
  x_axis: { type: 'category', data: ['1'] },
  annotations: [],
}

describe('chart options', () => {
  it('keeps heatmap coordinates and a zero color scale boundary', () => {
    const option = transformHeatmap({
      ...base,
      chart_type: 'monthly_heatmap',
      series: [{ name: '收益', type: 'heatmap', data: [{ x: '1', y: '2026', value: 3 }] }],
      annotations: [{ type: 'visualMap', min: 0, max: 5 }],
    })
    expect(option.series).toMatchObject([{ data: [['1', '2026', 3]] }])
    expect(option.visualMap).toMatchObject({ min: 0, max: 5 })
  })

  it('keeps candles and volume in separate series', () => {
    const option = transformKline({
      ...base,
      chart_type: 'kline',
      series: [
        { name: 'K线', type: 'candlestick', data: [[2, 3, 1, 4]] },
        { name: '成交量', type: 'bar', data: [50] },
      ],
    }, false)
    expect(option.series).toMatchObject([
      { type: 'candlestick', data: [[2, 3, 1, 4]] },
      { type: 'bar', data: [50] },
    ])
  })

  it('only attaches the initial capital marker when an equity series exists', () => {
    const chart = {
      ...base,
      chart_type: 'equity_curve' as const,
      annotations: [{ type: 'initial_capital', y: 100 }],
    }
    expect(transformEquityCurve({ ...chart, series: [] }, false).series).toEqual([])
    const series = [{ name: '权益', data: [101] }]
    expect(transformEquityCurve({ ...chart, series }, false).series).toMatchObject([
      { type: 'line', markLine: { data: [{ yAxis: 100 }] } },
    ])
  })
})

import type { EChartsOption } from 'echarts'
import type { NumericChartData } from '@shared/types'
import {
  baseOption,
  baseTooltip,
  baseGrid,
  baseXAxis,
  baseYAxis,
  getChartColors,
  withAlpha,
} from './baseConfig'

export function transformPnlDistribution(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const barSeries = chartData.series.find((s) => s.type === 'bar')
  const lineSeries = chartData.series.find((s) => s.type === 'line')

  const barData = (barSeries?.data || []).map((v: number) => {
    return {
      value: v,
      itemStyle: {
        color: withAlpha(COLORS.blue, 0.65),
        borderColor: COLORS.blue,
        borderWidth: 1,
        borderRadius: [3, 3, 0, 0],
      },
    }
  })

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    legend: {
      data: ['盈亏分布', '累计盈亏'],
      bottom: 0,
      icon: 'roundRect',
      itemWidth: 12,
      itemHeight: 3,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: { ...baseGrid, right: 62, bottom: 64 },
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: barSeries?.xAxisData || chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 10, margin: 10, hideOverlap: true },
      name: '盈亏 (USDT)',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
    },
    yAxis: [
      { ...baseYAxis(), name: '频次', nameTextStyle: { color: COLORS.textMuted, fontSize: 11 } },
      {
        ...baseYAxis(),
        name: '累计盈亏 (USDT)',
        nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
        axisLabel: { color: COLORS.textMuted, fontSize: 10.5, margin: 8 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '盈亏分布',
        type: 'bar',
        data: barData,
        xAxisIndex: 0,
        yAxisIndex: 0,
        barMaxWidth: 28,
        ...commonSeriesOpts,
      },
      {
        name: '累计盈亏',
        type: 'line',
        data: lineSeries?.data || [],
        xAxisIndex: 0,
        yAxisIndex: 1,
        showSymbol: false,
        symbol: 'none',
        lineStyle: { color: COLORS.accent, width: 2 },
        ...commonSeriesOpts,
      },
    ],
  }
}

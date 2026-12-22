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
  zoomSlider,
} from './baseConfig'

export function transformDrawdown(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: { ...baseGrid, bottom: 60 },
    xAxis: baseXAxis(chartData),
    yAxis: {
      ...baseYAxis(),
      name: '回撤 (%)',
      nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
      max: 0,
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, margin: 8, formatter: '{value}%' },
    },
    dataZoom: [{ type: 'inside' }, zoomSlider()],
    series: [{
      name: chartData.series[0]?.name || '回撤',
      type: 'line',
      data: chartData.series[0]?.data || [],
      showSymbol: false,
      symbol: 'none',
      lineStyle: { color: COLORS.negative, width: 1.5 },
      areaStyle: { color: withAlpha(COLORS.negative, 0.16) },
      ...commonSeriesOpts,
    }],
  }
}

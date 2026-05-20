import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformDrawdown(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: baseGrid,
    xAxis: baseXAxis(chartData),
    yAxis: {
      ...baseYAxis(),
      name: '回撤 (%)',
      nameTextStyle: { color: COLORS.text },
      max: 0,
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, formatter: '{value}%' },
    },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 25 }],
    series: [{
      name: chartData.series[0]?.name || '回撤',
      type: 'line',
      data: chartData.series[0]?.data || [],
      showSymbol: false,
      symbol: 'none',
      lineStyle: { color: COLORS.negative, width: 1.5 },
      areaStyle: { color: 'rgba(248,81,73,0.15)' },
      ...commonSeriesOpts,
    }],
  }
}

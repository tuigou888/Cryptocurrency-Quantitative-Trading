import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformReturnsBar(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const s = chartData.series[0]
  const colors = s?._colors || (s?.data || []).map((v: number) => v >= 0 ? COLORS.positive : COLORS.negative)
  const barData = (s?.data || []).map((v: number, i: number) => ({
    value: v,
    itemStyle: { color: colors[i] },
  }))

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: baseGrid,
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: {
        color: COLORS.textMuted,
        fontSize: 10,
        rotate: chartData.x_axis.data.length > 60 ? 45 : 0,
      },
    },
    yAxis: {
      ...baseYAxis(),
      name: '收益率 (%)',
      nameTextStyle: { color: COLORS.text },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, formatter: '{value}%' },
    },
    dataZoom: chartData.x_axis.data.length > 30
      ? [{ type: 'inside' }, { type: 'slider', bottom: 25 }]
      : undefined,
    series: [{
      name: chartData.series[0]?.name || '收益率',
      type: 'bar',
      data: barData,
      ...commonSeriesOpts,
    }],
  }
}

import type { EChartsOption } from 'echarts'
import type { NumericChartData } from '@shared/types'
import {
  baseOption,
  baseTooltip,
  baseGrid,
  baseXAxis,
  baseYAxis,
  getChartColors,
  zoomSlider,
} from './baseConfig'

export function transformReturnsBar(chartData: NumericChartData, useLarge: boolean): EChartsOption {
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
    itemStyle: { color: colors[i], borderRadius: v >= 0 ? [3, 3, 0, 0] : [0, 0, 3, 3] },
  }))

  const rotated = chartData.x_axis.data.length > 60
  const hasZoom = chartData.x_axis.data.length > 30

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: { ...baseGrid, bottom: hasZoom ? (rotated ? 88 : 62) : rotated ? 52 : 34 },
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: {
        color: COLORS.textMuted,
        fontSize: 10,
        margin: 10,
        rotate: rotated ? 45 : 0,
        hideOverlap: true,
      },
    },
    yAxis: {
      ...baseYAxis(),
      name: '收益率 (%)',
      nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, margin: 8, formatter: '{value}%' },
    },
    dataZoom: hasZoom ? [{ type: 'inside' }, zoomSlider()] : undefined,
    series: [{
      name: chartData.series[0]?.name || '收益率',
      type: 'bar',
      data: barData,
      barMaxWidth: 32,
      ...commonSeriesOpts,
    }],
  }
}

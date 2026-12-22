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

export function transformReturnDistribution(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const barData = (chartData.series[0]?.data || []).map((v: number) => ({
    value: v,
    itemStyle: {
      color: withAlpha(COLORS.blue, 0.65),
      borderColor: COLORS.blue,
      borderWidth: 1,
      borderRadius: [3, 3, 0, 0],
    },
  }))

  const meanAnn = chartData.annotations?.find((a) => a.type === 'mean_line')
  const markLines: Record<string, unknown>[] = []
  if (meanAnn) {
    markLines.push({
      xAxis: parseFloat(meanAnn.x as string),
      lineStyle: { color: COLORS.accent, type: 'dashed' },
      label: { formatter: meanAnn.text, color: COLORS.accent },
    })
  }

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: { ...baseGrid, bottom: 64 },
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 9, rotate: 30, margin: 8, hideOverlap: true },
      name: '收益率 (%)',
      nameLocation: 'middle',
      nameGap: 40,
      nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
    },
    yAxis: { ...baseYAxis(), name: '频次', nameTextStyle: { color: COLORS.textMuted, fontSize: 11 } },
    series: [{
      name: '频次',
      type: 'bar',
      data: barData,
      markLine: markLines.length > 0 ? { silent: true, symbol: 'none', data: markLines } : undefined,
      barMaxWidth: 40,
      ...commonSeriesOpts,
    }],
  }
}

export function transformRollingSharpe(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const s = chartData.series[0]
  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: { ...baseGrid, bottom: 60 },
    xAxis: baseXAxis(chartData),
    yAxis: { ...baseYAxis(), name: '夏普比率', nameTextStyle: { color: COLORS.textMuted, fontSize: 11 } },
    dataZoom: [{ type: 'inside' }, zoomSlider()],
    series: [{
      name: s?.name || '滚动夏普',
      type: 'line',
      data: s?.data || [],
      showSymbol: false,
      symbol: 'none',
      lineStyle: { color: COLORS.accent, width: 1.5 },
      areaStyle: { color: withAlpha(COLORS.accent, 0.1) },
      markLine: s?.markLine ? {
        silent: true,
        symbol: 'none',
        data: s.markLine.data || [],
      } : undefined,
      ...commonSeriesOpts,
    }],
  }
}

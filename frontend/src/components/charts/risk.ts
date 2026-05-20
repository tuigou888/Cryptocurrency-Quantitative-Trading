import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformReturnDistribution(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const barData = (chartData.series[0]?.data || []).map((v: number) => ({
    value: v,
    itemStyle: { color: 'rgba(74,144,217,0.7)', borderColor: '#6ab0ff', borderWidth: 1 },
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
    grid: baseGrid,
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 9, rotate: 30 },
      name: '收益率 (%)',
      nameTextStyle: { color: COLORS.text },
    },
    yAxis: { ...baseYAxis(), name: '频次', nameTextStyle: { color: COLORS.text } },
    series: [{
      name: '频次',
      type: 'bar',
      data: barData,
      markLine: markLines.length > 0 ? { silent: true, symbol: 'none', data: markLines } : undefined,
      barWidth: '90%',
      ...commonSeriesOpts,
    }],
  }
}

export function transformRollingSharpe(chartData: ChartData, useLarge: boolean): EChartsOption {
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
    grid: baseGrid,
    xAxis: baseXAxis(chartData),
    yAxis: { ...baseYAxis(), name: '夏普比率', nameTextStyle: { color: COLORS.text } },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 25 }],
    series: [{
      name: s?.name || '滚动夏普',
      type: 'line',
      data: s?.data || [],
      showSymbol: false,
      symbol: 'none',
      lineStyle: { color: COLORS.accent, width: 1.5 },
      markLine: s?.markLine ? {
        silent: true,
        symbol: 'none',
        data: s.markLine.data || [],
      } : undefined,
      ...commonSeriesOpts,
    }],
  }
}

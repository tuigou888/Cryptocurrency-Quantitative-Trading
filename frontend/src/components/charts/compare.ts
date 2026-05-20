import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformCompareBar(chartData: ChartData, useLarge: boolean, ct: string): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const s = chartData.series[0]
  const isReturn = ct === 'compare_return'
  const barData = (s?.data || []).map((v: number, i: number) => {
    let color = s?.itemStyle?.color || COLORS.blue
    if (isReturn) {
      color = (s?._colors || [])[i] || (v >= 0 ? COLORS.positive : COLORS.negative)
    }
    return { value: v, itemStyle: { color } }
  })

  const yLabel = ct === 'compare_return' ? '收益率 (%)'
    : ct === 'compare_sharpe' ? '夏普比率'
    : ct === 'compare_winrate' ? '胜率 (%)'
    : '最大回撤 (%)'

  const isPercent = ct === 'compare_return' || ct === 'compare_winrate' || ct === 'compare_maxdd'

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: baseGrid,
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5 },
      axisTick: { alignWithLabel: true },
    },
    yAxis: { ...baseYAxis(), name: yLabel, nameTextStyle: { color: COLORS.text } },
    series: [{
      name: chartData.series[0]?.name || '',
      type: 'bar',
      data: barData,
      label: s?.label?.show !== false
        ? {
            show: true,
            position: 'top',
            color: COLORS.textMuted,
            fontSize: 10,
            formatter: (p: unknown) => {
              const pv = p as Record<string, unknown>
              return `${pv.value}${isPercent ? '%' : ''}`
            },
          }
        : undefined,
      ...commonSeriesOpts,
    }],
  }
}

export function transformCompareEquity(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const colors = [COLORS.positive, COLORS.blue, COLORS.accent, COLORS.negative, '#a29bfe', '#fd79a8']
  const series = chartData.series.map((s, idx: number) => ({
    name: s.name,
    type: 'line',
    data: s.data,
    smooth: true,
    showSymbol: false,
    symbol: 'none',
    lineStyle: { color: colors[idx % colors.length], width: 2 },
    ...commonSeriesOpts,
  }))

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    legend: {
      data: chartData.series.map((s) => s.name),
      bottom: 0,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: baseGrid,
    xAxis: baseXAxis(chartData),
    yAxis: { ...baseYAxis(), name: '权益 (USDT)', nameTextStyle: { color: COLORS.text } },
    dataZoom: [{ type: 'inside' }, { type: 'slider', bottom: 25 }],
    series,
  }
}

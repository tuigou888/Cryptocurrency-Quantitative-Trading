import type { EChartsOption, LineSeriesOption } from 'echarts'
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

export function transformCompareBar(chartData: NumericChartData, useLarge: boolean, ct: string): EChartsOption {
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
    return { value: v, itemStyle: { color, borderRadius: v >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] } }
  })

  const yLabel = ct === 'compare_return' ? '收益率 (%)'
    : ct === 'compare_sharpe' ? '夏普比率'
    : ct === 'compare_winrate' ? '胜率 (%)'
    : '最大回撤 (%)'

  const isPercent = ct === 'compare_return' || ct === 'compare_winrate' || ct === 'compare_maxdd'

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    grid: { ...baseGrid, top: 42 },
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, margin: 10, interval: 0, hideOverlap: true },
      axisTick: { show: false, alignWithLabel: true },
    },
    yAxis: {
      ...baseYAxis(),
      name: yLabel,
      nameTextStyle: { color: COLORS.textMuted, fontSize: 11 },
    },
    series: [{
      name: chartData.series[0]?.name || '',
      type: 'bar',
      data: barData,
      barMaxWidth: 44,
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

export function transformCompareEquity(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const colors = [COLORS.positive, COLORS.blue, COLORS.accent, COLORS.negative, '#a29bfe', '#fd79a8']
  const series = chartData.series.map<LineSeriesOption>((s, idx: number) => ({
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
      icon: 'roundRect',
      itemWidth: 12,
      itemHeight: 3,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: { ...baseGrid, bottom: 68 },
    xAxis: baseXAxis(chartData),
    yAxis: { ...baseYAxis(), name: '权益 (USDT)', nameTextStyle: { color: COLORS.textMuted, fontSize: 11 } },
    dataZoom: [{ type: 'inside' }, zoomSlider()],
    series,
  }
}

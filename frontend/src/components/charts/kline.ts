import type { EChartsOption } from 'echarts'
import type { KlineChartData } from '@shared/types'
import { baseOption, getChartColors, withAlpha, zoomSlider } from './baseConfig'

export function transformKline(chartData: KlineChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  return {
    ...baseOption(chartData),
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'cross' },
      backgroundColor: COLORS.tooltipBg,
      borderColor: COLORS.tooltipBorder,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: COLORS.tooltipText, fontSize: 12 },
    },
    legend: {
      data: ['K线', '成交量'],
      bottom: 0,
      icon: 'roundRect',
      itemWidth: 12,
      itemHeight: 3,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: [
      { left: 62, right: 24, top: 20, height: '48%' },
      { left: 62, right: 24, top: '64%', height: '14%' },
    ],
    xAxis: [
      {
        type: 'category',
        data: chartData.x_axis.data,
        axisLine: { lineStyle: { color: COLORS.grid } },
        axisTick: { show: false },
        axisLabel: { color: COLORS.textMuted, fontSize: 10, rotate: 30, margin: 8, hideOverlap: true },
        gridIndex: 0,
        splitLine: { show: false },
      },
      {
        type: 'category',
        data: chartData.x_axis.data,
        axisLine: { lineStyle: { color: COLORS.grid } },
        axisTick: { show: false },
        axisLabel: { show: false },
        gridIndex: 1,
        splitLine: { show: false },
      },
    ],
    yAxis: [
      {
        type: 'value',
        scale: true,
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { lineStyle: { color: COLORS.grid, type: 'dashed' } },
        axisLabel: { color: COLORS.textMuted, fontSize: 10, margin: 8 },
        gridIndex: 0,
      },
      {
        type: 'value',
        axisLine: { show: false },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { color: COLORS.textMuted, fontSize: 9, margin: 8 },
        gridIndex: 1,
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { ...zoomSlider(), xAxisIndex: [0, 1] },
    ],
    series: [
      {
        name: 'K线',
        type: 'candlestick',
        data: chartData.series[0]?.data || [],
        xAxisIndex: 0,
        yAxisIndex: 0,
        itemStyle: {
          color: COLORS.positive,
          color0: COLORS.negative,
          borderColor: COLORS.positive,
          borderColor0: COLORS.negative,
        },
        ...commonSeriesOpts,
      },
      {
        name: '成交量',
        type: 'bar',
        data: chartData.series[1]?.data || [],
        xAxisIndex: 1,
        yAxisIndex: 1,
        itemStyle: { color: withAlpha(COLORS.blue, 0.45) },
        ...commonSeriesOpts,
      },
    ],
  }
}

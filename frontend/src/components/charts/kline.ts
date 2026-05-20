import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, getChartColors } from './baseConfig'

export function transformKline(chartData: ChartData, useLarge: boolean): EChartsOption {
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
      axisPointer: { type: 'cross' },
      backgroundColor: COLORS.tooltipBg,
      borderColor: COLORS.tooltipBorder,
      textStyle: { color: COLORS.tooltipText, fontSize: 12 },
    },
    legend: {
      data: ['K线', '成交量'],
      bottom: 0,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: [
      { left: 65, right: 25, top: 60, height: '55%' },
      { left: 65, right: 25, top: '72%', height: '16%' },
    ],
    xAxis: [
      {
        type: 'category',
        data: chartData.x_axis.data,
        axisLabel: { color: COLORS.textMuted, fontSize: 10, rotate: 30 },
        gridIndex: 0,
        splitLine: { show: false },
      },
      {
        type: 'category',
        data: chartData.x_axis.data,
        axisLabel: { show: false },
        gridIndex: 1,
        splitLine: { show: false },
      },
    ],
    yAxis: [
      {
        type: 'value',
        scale: true,
        splitLine: { lineStyle: { color: COLORS.grid, type: 'dashed' } },
        axisLabel: { color: COLORS.textMuted, fontSize: 10 },
        gridIndex: 0,
      },
      {
        type: 'value',
        splitLine: { show: false },
        axisLabel: { color: COLORS.textMuted, fontSize: 9 },
        gridIndex: 1,
      },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1] },
      { type: 'slider', xAxisIndex: [0, 1], bottom: 25 },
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
        itemStyle: { color: 'rgba(74,74,106,0.6)' },
        ...commonSeriesOpts,
      },
    ],
  }
}

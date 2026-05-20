import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformPnlDistribution(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const barSeries = chartData.series.find((s) => s.type === 'bar')
  const lineSeries = chartData.series.find((s) => s.type === 'line')

  const barData = (barSeries?.data || []).map((v: number) => {
    return { value: v, itemStyle: { color: 'rgba(74,144,217,0.7)', borderColor: '#6ab0ff', borderWidth: 1 } }
  })

  return {
    ...baseOption(chartData),
    tooltip: { ...baseTooltip(), trigger: 'axis' },
    legend: {
      data: ['盈亏分布', '累计盈亏'],
      bottom: 0,
      textStyle: { color: COLORS.text, fontSize: 11 },
    },
    grid: { ...baseGrid, right: 70 },
    xAxis: {
      ...baseXAxis(chartData),
      type: 'category',
      data: barSeries?.xAxisData || chartData.x_axis.data,
      axisLabel: { color: COLORS.textMuted, fontSize: 10 },
      name: '盈亏 (USDT)',
      nameTextStyle: { color: COLORS.text },
    },
    yAxis: [
      { ...baseYAxis(), name: '频次', nameTextStyle: { color: COLORS.text } },
      {
        ...baseYAxis(),
        name: '累计盈亏 (USDT)',
        nameTextStyle: { color: COLORS.text },
        axisLabel: { color: COLORS.textMuted, fontSize: 10.5 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '盈亏分布',
        type: 'bar',
        data: barData,
        xAxisIndex: 0,
        yAxisIndex: 0,
        ...commonSeriesOpts,
      },
      {
        name: '累计盈亏',
        type: 'line',
        data: lineSeries?.data || [],
        xAxisIndex: 0,
        yAxisIndex: 1,
        showSymbol: false,
        symbol: 'none',
        lineStyle: { color: COLORS.accent, width: 2 },
        ...commonSeriesOpts,
      },
    ],
  }
}

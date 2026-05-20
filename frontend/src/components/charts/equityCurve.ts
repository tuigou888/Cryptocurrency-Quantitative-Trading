import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, baseTooltip, baseGrid, baseXAxis, baseYAxis, getChartColors } from './baseConfig'

export function transformEquityCurve(chartData: ChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const series = chartData.series.map((s, idx: number) => {
    const isBench = s.name && s.name.includes('基准')
    return {
      name: s.name,
      type: 'line',
      data: s.data,
      smooth: s.smooth !== false,
      showSymbol: false,
      symbol: 'none',
      lineStyle: s.lineStyle || (isBench
        ? { color: COLORS.accent, type: 'dashed', width: 1.5 }
        : { color: COLORS.positive, width: 2 }),
      areaStyle: s.areaStyle
        ? (idx === 0 ? { color: 'rgba(63,185,80,0.08)' } : undefined)
        : undefined,
      ...commonSeriesOpts,
    }
  })

  const markLines: Record<string, unknown> = {}
  for (const ann of chartData.annotations || []) {
    if (ann.type === 'initial_capital') {
      markLines.yAxis = ann.y
      markLines.lineStyle = { color: COLORS.accent, type: 'dashed' }
      markLines.label = { formatter: `初始资金 $${(ann.y as number).toLocaleString()}` }
    }
  }
  if (markLines.yAxis !== undefined) {
    series[0].markLine = { silent: true, data: [markLines] }
  }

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

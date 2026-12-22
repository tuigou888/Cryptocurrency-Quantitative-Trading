import type { EChartsOption, LineSeriesOption } from 'echarts'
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

export function transformEquityCurve(chartData: NumericChartData, useLarge: boolean): EChartsOption {
  const COLORS = getChartColors()
  const commonSeriesOpts: Record<string, unknown> = {}
  if (useLarge) {
    commonSeriesOpts.large = true
    commonSeriesOpts.sampling = 'lttb'
  }

  const series = chartData.series.map<LineSeriesOption>((s, idx: number) => {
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
        ? (idx === 0 ? { color: withAlpha(COLORS.positive, 0.1) } : undefined)
        : undefined,
      ...commonSeriesOpts,
    }
  })

  for (const ann of chartData.annotations || []) {
    if (series[0] && ann.type === 'initial_capital' && typeof ann.y === 'number') {
      series[0].markLine = {
        silent: true,
        data: [{
          yAxis: ann.y,
          lineStyle: { color: COLORS.accent, type: 'dashed' },
          label: { formatter: `初始资金 $${ann.y.toLocaleString()}`, color: COLORS.textMuted },
        }],
      }
    }
  }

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

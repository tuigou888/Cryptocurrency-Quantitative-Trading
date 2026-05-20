import type { EChartsOption } from 'echarts'
import type { ChartData } from './baseConfig'
import { baseOption, getChartColors } from './baseConfig'

export function transformHeatmap(chartData: ChartData): EChartsOption {
  const COLORS = getChartColors()
  const s = chartData.series[0]
  if (!s || !s.data || s.data.length === 0) {
    return {
      backgroundColor: 'transparent',
      title: { text: chartData.title, left: 'center', textStyle: { color: COLORS.titleText } },
      graphic: { type: 'text', left: 'center', top: 'center', style: { text: '数据不足', fill: COLORS.subtitleText } },
    }
  }

  const yAxisData = s.yAxisData || []
  const xAxisData = chartData.x_axis.data || []
  const visualMapAnn = chartData.annotations?.find((a) => a.type === 'visualMap') || {}
  const heatData = s.data.map((d: Record<string, unknown>) => [d.x, d.y, d.value])

  return {
    ...baseOption(chartData),
    tooltip: {
      position: 'top',
      backgroundColor: COLORS.tooltipBg,
      borderColor: COLORS.tooltipBorder,
      textStyle: { color: COLORS.tooltipText },
      formatter: (params: unknown) => {
        const p = params as Record<string, unknown>
        const v = p.value as [string | number, string | number, number]
        return `${v[1]}年${v[0]}月: ${v[2]}%`
      },
    },
    grid: { left: 80, right: 30, top: 60, bottom: 60 },
    xAxis: {
      type: 'category',
      data: xAxisData,
      splitArea: { show: true },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, formatter: '{value}月' },
    },
    yAxis: {
      type: 'category',
      data: yAxisData,
      splitArea: { show: true },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5 },
    },
    visualMap: {
      min: (visualMapAnn as Record<string, unknown>).min || -10,
      max: (visualMapAnn as Record<string, unknown>).max || 10,
      calculable: true,
      orient: 'horizontal',
      left: 'center',
      bottom: 10,
      inRange: { color: ((visualMapAnn as Record<string, unknown>).inRange as Record<string, unknown>)?.color || [COLORS.negative, 'rgba(48,54,61,0.3)', COLORS.positive] },
      textStyle: { color: COLORS.textMuted },
    },
    series: [{
      name: s.name || '月度收益率',
      type: 'heatmap',
      data: heatData,
      label: {
        show: s.label?.show !== false,
        color: COLORS.tooltipText,
        fontSize: 10,
        formatter: (p: unknown) => {
          const pv = p as Record<string, unknown>
          const val = pv.value as unknown[]
          return `${val[2]}%`
        },
      },
      emphasis: {
        itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0,0,0,0.5)' },
      },
    }],
  }
}

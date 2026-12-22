import type { EChartsOption } from 'echarts'
import type { HeatmapChartData } from '@shared/types'
import { baseOption, getChartColors, withAlpha } from './baseConfig'

export function transformHeatmap(chartData: HeatmapChartData): EChartsOption {
  const COLORS = getChartColors()
  const s = chartData.series[0]
  if (!s || !s.data || s.data.length === 0) {
    return {
      backgroundColor: 'transparent',
      graphic: { type: 'text', left: 'center', top: 'center', style: { text: '数据不足', fill: COLORS.subtitleText } },
    }
  }

  const yAxisData = s.yAxisData || []
  const xAxisData = chartData.x_axis.data || []
  const visualMapAnn = chartData.annotations?.find((a) => a.type === 'visualMap')
  const heatData = s.data.map((d) => [d.x, d.y, d.value])

  return {
    ...baseOption(chartData),
    tooltip: {
      position: 'top',
      confine: true,
      backgroundColor: COLORS.tooltipBg,
      borderColor: COLORS.tooltipBorder,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: COLORS.tooltipText, fontSize: 12 },
      formatter: (params: unknown) => {
        const p = params as Record<string, unknown>
        const v = p.value as [string | number, string | number, number]
        return `${v[1]}年${v[0]}月: ${v[2]}%`
      },
    },
    grid: { left: 66, right: 20, top: 14, bottom: 62 },
    xAxis: {
      type: 'category',
      data: xAxisData,
      splitArea: { show: true },
      axisLine: { lineStyle: { color: COLORS.grid } },
      axisTick: { show: false },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, formatter: '{value}月', margin: 8 },
    },
    yAxis: {
      type: 'category',
      data: yAxisData,
      splitArea: { show: true },
      axisLine: { lineStyle: { color: COLORS.grid } },
      axisTick: { show: false },
      axisLabel: { color: COLORS.textMuted, fontSize: 10.5, margin: 8 },
    },
    visualMap: {
      min: visualMapAnn?.min ?? -10,
      max: visualMapAnn?.max ?? 10,
      calculable: false,
      orient: 'horizontal',
      left: 'center',
      bottom: 8,
      itemWidth: 12,
      itemHeight: 110,
      textStyle: { color: COLORS.textMuted, fontSize: 10.5 },
      inRange: {
        color: visualMapAnn?.inRange?.color || [
          COLORS.negative,
          withAlpha(COLORS.negative, 0.25),
          'rgba(128, 140, 158, 0.22)',
          withAlpha(COLORS.positive, 0.25),
          COLORS.positive,
        ],
      },
    },
    series: [{
      name: s.name || '月度收益率',
      type: 'heatmap',
      data: heatData,
      itemStyle: {
        borderColor: COLORS.cardBg,
        borderWidth: 2,
        borderRadius: 4,
      },
      label: {
        show: s.label?.show !== false,
        color: '#f8fafc',
        textBorderColor: 'rgba(8, 12, 20, 0.45)',
        textBorderWidth: 1,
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

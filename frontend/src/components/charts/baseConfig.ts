import type { EChartsOption } from 'echarts'

export interface ChartData {
  chart_type: string
  title: string
  subtitle: string
  x_axis: { type: string; data: unknown[] }
  series: {
    name: string
    type?: string
    data: unknown[]
    smooth?: boolean
    lineStyle?: Record<string, unknown>
    areaStyle?: Record<string, unknown>
    xAxisData?: unknown[]
    yAxisData?: unknown[]
    _colors?: string[]
    itemStyle?: Record<string, unknown>
    label?: Record<string, unknown>
    markLine?: Record<string, unknown>
  }[]
  annotations: { type: string; [key: string]: unknown }[]
}

/**
 * Read a CSS variable value from the document.
 * Falls back to the provided default if the variable is not found.
 */
function cssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return val || fallback
}

/**
 * Get the current chart color palette from CSS variables.
 * This makes charts automatically adapt to theme changes.
 */
export function getChartColors() {
  return {
    positive: cssVar('--color-long', '#3fb950'),
    negative: cssVar('--color-short', '#f85149'),
    accent: cssVar('--color-accent', '#f59e0b'),
    blue: cssVar('--color-chart-line', '#58a6ff'),
    text: cssVar('--text-secondary', '#c9d1d9'),
    textMuted: cssVar('--text-muted', '#8b949e'),
    grid: cssVar('--border-color-subtle', 'rgba(48,54,61,0.5)'),
    tooltipBg: cssVar('--bg-elevated', 'rgba(28,35,51,0.95)'),
    tooltipBorder: cssVar('--border-color-light', '#30363d'),
    tooltipText: cssVar('--text-primary', '#f0f6fc'),
    titleText: cssVar('--text-primary', '#f0f6fc'),
    subtitleText: cssVar('--text-muted', '#8b949e'),
    cardBg: cssVar('--bg-card', '#161b22'),
  } as const
}

/**
 * Legacy constant export for backward compatibility.
 * Prefer getChartColors() for theme-aware charts.
 */
export const COLORS = getChartColors()

export function baseTitle(chartData: ChartData): Record<string, unknown> {
  const c = getChartColors()
  return {
    text: chartData.title,
    subtext: chartData.subtitle || '',
    left: 'center',
    textStyle: { color: c.titleText, fontSize: 15 },
    subtextStyle: { color: c.subtitleText, fontSize: 11 },
  }
}

export function baseTooltip(): Record<string, unknown> {
  const c = getChartColors()
  return {
    trigger: 'axis',
    backgroundColor: c.tooltipBg,
    borderColor: c.tooltipBorder,
    textStyle: { color: c.tooltipText, fontSize: 12 },
    axisPointer: {
      type: 'cross',
      crossStyle: { color: c.textMuted },
      label: {
        backgroundColor: c.cardBg,
        color: c.tooltipText,
      },
    },
  }
}

export function baseXAxis(chartData: ChartData): Record<string, unknown> {
  const c = getChartColors()
  return {
    type: chartData.x_axis.type === 'datetime' ? 'time' : 'category',
    data: chartData.x_axis.data,
    axisLine: { lineStyle: { color: c.grid } },
    axisTick: { lineStyle: { color: c.grid } },
    axisLabel: { color: c.textMuted, fontSize: 10.5 },
    splitLine: { show: false },
  }
}

export function baseYAxis(extra: Record<string, unknown> = {}): Record<string, unknown> {
  const c = getChartColors()
  return {
    type: 'value',
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: c.textMuted, fontSize: 10.5 },
    splitLine: { lineStyle: { color: c.grid, type: 'dashed' } },
    ...extra,
  }
}

export const baseGrid = {
  left: 65,
  right: 25,
  top: 60,
  bottom: 50,
} as const

export function baseOption(chartData: ChartData): EChartsOption {
  return {
    backgroundColor: 'transparent',
    title: baseTitle(chartData),
  }
}

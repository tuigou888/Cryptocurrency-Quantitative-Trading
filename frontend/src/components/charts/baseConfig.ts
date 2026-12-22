import type { EChartsOption } from 'echarts'

import type { ChartData } from '@shared/types'
export type { ChartData } from '@shared/types'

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
    accent: cssVar('--color-accent', '#f5a623'),
    blue: cssVar('--color-chart-line', '#58a6ff'),
    text: cssVar('--text-secondary', '#b8c4d6'),
    textPrimary: cssVar('--text-primary', '#edf2f9'),
    textMuted: cssVar('--text-muted', '#7d8da3'),
    grid: cssVar('--border-color-subtle', 'rgba(43,60,82,0.55)'),
    tooltipBg: cssVar('--bg-elevated', '#162131'),
    tooltipBorder: cssVar('--border-color-light', '#2b3c52'),
    tooltipText: cssVar('--text-primary', '#edf2f9'),
    titleText: cssVar('--text-primary', '#edf2f9'),
    subtitleText: cssVar('--text-muted', '#7d8da3'),
    cardBg: cssVar('--bg-card', '#101823'),
  } as const
}

/** Convert a hex color to rgba with the given opacity. */
export function withAlpha(color: string, alpha: number): string {
  const raw = color.trim()
  if (raw.startsWith('#')) {
    let hex = raw.slice(1)
    if (hex.length === 3) {
      hex = hex
        .split('')
        .map((c) => c + c)
        .join('')
    }
    if (hex.length === 6) {
      const r = parseInt(hex.slice(0, 2), 16)
      const g = parseInt(hex.slice(2, 4), 16)
      const b = parseInt(hex.slice(4, 6), 16)
      if ([r, g, b].every((n) => Number.isFinite(n))) {
        return `rgba(${r}, ${g}, ${b}, ${alpha})`
      }
    }
  }
  return raw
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
    confine: true,
    backgroundColor: c.tooltipBg,
    borderColor: c.tooltipBorder,
    borderWidth: 1,
    padding: [8, 10],
    extraCssText: 'box-shadow: 0 8px 24px rgba(0, 0, 0, 0.32); border-radius: 8px;',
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
    axisTick: { show: false },
    axisLabel: { color: c.textMuted, fontSize: 10.5, margin: 10, hideOverlap: true },
    splitLine: { show: false },
  }
}

export function baseYAxis(extra: Record<string, unknown> = {}): Record<string, unknown> {
  const c = getChartColors()
  return {
    type: 'value',
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: c.textMuted, fontSize: 10.5, margin: 8 },
    splitLine: { lineStyle: { color: c.grid, type: 'dashed' } },
    ...extra,
  }
}

export const baseGrid = {
  left: 62,
  right: 24,
  top: 34,
  bottom: 34,
} as const

/** Shared styled dataZoom slider (leaves room for legend at the bottom). */
export function zoomSlider(): Record<string, unknown> {
  const c = getChartColors()
  return {
    type: 'slider',
    height: 16,
    bottom: 24,
    borderColor: 'transparent',
    backgroundColor: withAlpha(c.grid, 0.35),
    fillerColor: withAlpha(c.accent, 0.16),
    handleStyle: { color: c.accent, borderColor: c.accent },
    moveHandleStyle: { color: c.accent, opacity: 0.6 },
    dataBackground: {
      lineStyle: { color: c.grid },
      areaStyle: { color: withAlpha(c.grid, 0.35) },
    },
    selectedDataBackground: {
      lineStyle: { color: c.accent },
      areaStyle: { color: withAlpha(c.accent, 0.12) },
    },
    textStyle: { color: c.textMuted, fontSize: 10 },
    brushSelect: false,
  }
}

export function baseOption(_chartData: ChartData): EChartsOption {
  return {
    backgroundColor: 'transparent',
    animationDuration: 350,
    animationEasing: 'cubicOut',
  }
}

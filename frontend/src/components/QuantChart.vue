<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch, computed, nextTick } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart, BarChart, CandlestickChart, HeatmapChart } from 'echarts/charts'
import {
  TitleComponent,
  TooltipComponent,
  GridComponent,
  LegendComponent,
  DataZoomComponent,
  VisualMapComponent,
  MarkLineComponent,
  GraphicComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption } from 'echarts'
import Icons from './Icons.vue'
import type { ChartData } from './charts'
import {
  transformEquityCurve,
  transformDrawdown,
  transformHeatmap,
  transformPnlDistribution,
  transformReturnsBar,
  transformKline,
  transformCompareBar,
  transformCompareEquity,
  transformReturnDistribution,
  transformRollingSharpe,
} from './charts'

echarts.use([
  LineChart, BarChart, CandlestickChart, HeatmapChart,
  TitleComponent, TooltipComponent, GridComponent, LegendComponent,
  DataZoomComponent, VisualMapComponent, MarkLineComponent, GraphicComponent,
  CanvasRenderer,
])

const props = withDefaults(defineProps<{
  chartData: ChartData | null
  loading?: boolean
  height?: string
  largeThreshold?: number
  title?: string
}>(), {
  loading: false,
  height: '400px',
  largeThreshold: 5000,
  title: '',
})

const displayTitle = computed(() => props.title || props.chartData?.title || '')
const displaySubtitle = computed(() => props.chartData?.subtitle || '')

const emit = defineEmits<{
  retry: []
}>()

const chartContainer = ref<HTMLElement | null>(null)
let chartInstance: ReturnType<typeof echarts.init> | null = null
const hasError = ref(false)
const isRendered = ref(false)
let resizeObserver: ResizeObserver | null = null

function countTotalDataPoints(chartData: ChartData): number {
  let total = 0
  for (const s of chartData.series || []) {
    if (s.data && Array.isArray(s.data)) {
      if (s.type === 'candlestick' && Array.isArray(s.data[0])) {
        total += s.data.length * 4
      } else if (s.type === 'heatmap') {
        total += s.data.length * 3
      } else {
        total += s.data.length
      }
    }
  }
  return total
}

function transformToEChartsOption(chartData: ChartData): EChartsOption {
  const { chart_type: ct } = chartData
  const dataPointCount = countTotalDataPoints(chartData)
  const useLarge = dataPointCount > props.largeThreshold

  switch (ct) {
    case 'equity_curve':
      return transformEquityCurve(chartData, useLarge)
    case 'drawdown':
      return transformDrawdown(chartData, useLarge)
    case 'monthly_heatmap':
      return transformHeatmap(chartData)
    case 'pnl_distribution':
      return transformPnlDistribution(chartData, useLarge)
    case 'daily_returns':
    case 'weekly_returns':
    case 'monthly_returns':
      return transformReturnsBar(chartData, useLarge)
    case 'kline':
      return transformKline(chartData, useLarge)
    case 'compare_return':
    case 'compare_sharpe':
    case 'compare_winrate':
    case 'compare_maxdd':
      return transformCompareBar(chartData, useLarge, ct)
    case 'compare_equity':
      return transformCompareEquity(chartData, useLarge)
    case 'return_distribution':
      return transformReturnDistribution(chartData, useLarge)
    case 'rolling_sharpe':
      return transformRollingSharpe(chartData, useLarge)
    default:
      return {
        backgroundColor: 'transparent',
        graphic: {
          type: 'text',
          left: 'center',
          top: 'center',
          style: { text: `图表类型 ${ct} 暂未适配`, fill: '#7d8da3' },
        },
      }
  }
}

function renderChart() {
  if (!chartContainer.value) return
  if (!props.chartData || !props.chartData.series) {
    isRendered.value = false
    return
  }

  try {
    if (!chartInstance) {
      chartInstance = echarts.init(chartContainer.value, undefined, {
        renderer: 'canvas',
      })
    }

    const option = transformToEChartsOption(props.chartData)
    chartInstance.setOption(option, { notMerge: true })
    isRendered.value = true
    hasError.value = false
  } catch (e) {
    console.error('[QuantChart] 渲染失败:', e)
    hasError.value = true
    isRendered.value = false
  }
}

function handleResize() {
  if (chartInstance) {
    chartInstance.resize()
  }
}

function handleRetry() {
  hasError.value = false
  emit('retry')
  nextTick(() => renderChart())
}

watch(() => props.chartData, () => {
  nextTick(() => renderChart())
}, { deep: true })

let themeObserver: MutationObserver | undefined

onMounted(() => {
  nextTick(() => renderChart())

  if (chartContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      handleResize()
    })
    resizeObserver.observe(chartContainer.value)
  }

  window.addEventListener('resize', handleResize)

  themeObserver = new MutationObserver(() => {
    if (chartInstance && props.chartData) {
      nextTick(() => renderChart())
    }
  })
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  themeObserver?.disconnect()
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (chartInstance) {
    chartInstance.dispose()
    chartInstance = null
  }
})

const containerStyle = computed(() => ({
  width: '100%',
  height: props.height,
  position: 'relative' as const,
}))
</script>

<template>
  <div class="quant-chart-wrapper">
    <div v-if="displayTitle || displaySubtitle" class="chart-header">
      <div v-if="displayTitle" class="chart-title">
        <span class="chart-title-mark"></span>
        <span>{{ displayTitle }}</span>
      </div>
      <div v-if="displaySubtitle" class="chart-subtitle">{{ displaySubtitle }}</div>
    </div>
    <div :style="containerStyle">
      <div ref="chartContainer" class="chart-surface"></div>
      <div v-if="!isRendered && !hasError && !loading" class="chart-placeholder">
        <span class="placeholder-text">请加载图表数据</span>
      </div>
      <div v-if="loading" class="chart-loading">
        <div class="loading-spinner"></div>
        <span class="loading-text">加载图表...</span>
      </div>
      <div v-if="hasError" class="chart-error">
        <Icons name="alert-triangle" :size="24" />
        <span>图表渲染失败</span>
        <button class="btn btn-sm btn-primary" @click="handleRetry">重试</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.quant-chart-wrapper {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.chart-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.chart-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
  line-height: 1.3;
}

.chart-title-mark {
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: var(--color-accent);
  flex-shrink: 0;
}

.chart-subtitle {
  font-size: 11.5px;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  line-height: 1.4;
  text-align: right;
}

.chart-surface {
  width: 100%;
  height: 100%;
}

.chart-placeholder,
.chart-loading,
.chart-error {
  position: absolute;
  inset: 0;
  background: var(--bg-card);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-secondary);
  border-radius: var(--radius-md);
  z-index: 2;
}

.chart-error {
  color: var(--color-danger);
}

.placeholder-text {
  font-size: 13px;
  color: var(--text-muted);
}

.loading-spinner {
  width: 30px;
  height: 30px;
  border: 2.5px solid var(--border-color);
  border-top-color: var(--color-accent);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.loading-text {
  font-size: 13px;
  color: var(--text-muted);
}
</style>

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
import type { EChartsOption, ECharts } from 'echarts'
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

const emit = defineEmits<{
  retry: []
}>()

const chartContainer = ref<HTMLElement | null>(null)
let chartInstance: ECharts | null = null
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
  const ct = chartData.chart_type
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
        title: { text: chartData.title || '', left: 'center', textStyle: { color: '#e0e0f0' } },
        graphic: { type: 'text', left: 'center', top: 'center', style: { text: `图表类型 ${ct} 暂未适配`, fill: '#8888aa' } },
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
    chartInstance.setOption(option, { notMerge: false })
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

onMounted(() => {
  nextTick(() => renderChart())

  if (chartContainer.value) {
    resizeObserver = new ResizeObserver(() => {
      handleResize()
    })
    resizeObserver.observe(chartContainer.value)
  }

  window.addEventListener('resize', handleResize)

  // Re-render on theme change
  const observer = new MutationObserver(() => {
    if (chartInstance && props.chartData) {
      nextTick(() => renderChart())
    }
  })
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  if (chartInstance) {
    chartInstance.dispose()
    chartInstance = null
  }
})

const chartKey = computed(() => props.chartData?.chart_type ?? '')

const containerStyle = computed(() => ({
  width: '100%',
  height: props.height,
  position: 'relative' as const,
}))
</script>

<template>
  <div class="quant-chart-wrapper">
    <div v-if="displayTitle" class="chart-title">
      <Icons name="activity" :size="16" />
      <span>{{ displayTitle }}</span>
    </div>
    <div ref="chartContainer" :key="chartKey" :style="containerStyle">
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
  display: flex;
  flex-direction: column;
}

.chart-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-secondary, #8888aa);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 8px;
}

.chart-placeholder,
.chart-loading,
.chart-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  min-height: 250px;
  gap: 12px;
  color: var(--text-secondary, #8888aa);
}

.chart-error {
  color: var(--color-danger, #ff4757);
}

.loading-spinner {
  width: 32px;
  height: 32px;
  border: 3px solid var(--color-accent-subtle, rgba(245,158,11,0.2));
  border-top-color: var(--color-accent, #f59e0b);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.loading-text {
  font-size: 13px;
  color: var(--text-muted, #8b949e);
}

.btn-sm {
  padding: 6px 14px;
  font-size: 12px;
  border: none;
  border-radius: 6px;
  cursor: pointer;
}

.btn-primary {
  background: var(--color-accent, #f59e0b);
  color: var(--bg-primary, #0a0e17);
}
</style>

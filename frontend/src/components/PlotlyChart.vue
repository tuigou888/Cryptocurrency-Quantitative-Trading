<script lang="ts">
let plotlyLoadPromise: Promise<typeof window.Plotly> | null = null;
</script>

<script setup lang="ts">
import { ref, onMounted, watch, onBeforeUnmount, computed, nextTick } from 'vue';
import Icons from './Icons.vue';
import { useTheme } from '@composables/useTheme';

defineOptions({ inheritAttrs: false });

const props = withDefaults(defineProps<{
  data?: unknown[];
  layout?: Record<string, unknown>;
  config?: Record<string, unknown>;
  chart?: { data: unknown[]; layout?: unknown };
  style?: Record<string, string>;
  title?: string;
  loading?: boolean;
}>(), {
  layout: () => ({}),
  config: () => ({ responsive: false, displaylogo: false }),
  style: () => ({ width: '100%', height: '360px' }),
  title: '',
  loading: false,
});

const { theme } = useTheme();

function cssVar(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

const chartContainer = ref<HTMLElement | null>(null);
const isLoaded = ref(false);
const hasError = ref(false);

function loadPlotly(): Promise<typeof window.Plotly> {
  if (window.Plotly) {
    return Promise.resolve(window.Plotly);
  }
  if (plotlyLoadPromise) return plotlyLoadPromise;

  plotlyLoadPromise = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = '/api/assets/plotly.min.js';
    script.async = true;
    script.onload = () => resolve(window.Plotly);
    script.onerror = () => {
      plotlyLoadPromise = null;
      reject(new Error('Failed to load Plotly'));
    };
    document.head.appendChild(script);
  });
  return plotlyLoadPromise;
}

const defaultLayout = computed(() => {
  // Reference theme so layout refreshes when the user switches themes.
  void theme.value;
  const text = cssVar('--text-secondary', '#b8c4d6');
  const muted = cssVar('--text-muted', '#7d8da3');
  const grid = cssVar('--border-color-subtle', 'rgba(43,60,82,0.55)');
  const border = cssVar('--border-color-light', '#2b3c52');
  const elevated = cssVar('--bg-elevated', '#162131');
  const primary = cssVar('--text-primary', '#edf2f9');

  return {
    paper_bgcolor: 'rgba(0,0,0,0)',
    plot_bgcolor: 'rgba(0,0,0,0)',
    font: {
      color: text,
      family: 'Inter, IBM Plex Sans, Noto Sans CJK SC, sans-serif',
      size: 11,
    },
    margin: { l: 58, r: 18, t: 16, b: 40 },
    xaxis: {
      gridcolor: grid,
      gridwidth: 0.5,
      zerolinecolor: border,
      tickfont: { size: 10.5, color: muted },
      tickformatstops: [{ dtickrange: [null, 86400000], value: '%m-%d' }, { dtickrange: [86400000, null], value: '%Y-%m' }],
      ticklen: 3,
      tickcolor: grid,
      linecolor: grid,
    },
    yaxis: {
      gridcolor: grid,
      gridwidth: 0.5,
      zerolinecolor: border,
      tickfont: { size: 10.5, color: muted },
      ticklen: 3,
      tickcolor: grid,
      linecolor: grid,
    },
    hoverlabel: {
      bgcolor: elevated,
      bordercolor: border,
      font: { color: primary, size: 11.5, family: 'JetBrains Mono, monospace' },
      namelength: -1,
    },
    showlegend: true,
    legend: {
      x: 0.01,
      y: 0.99,
      xanchor: 'left',
      yanchor: 'top',
      bgcolor: 'rgba(0,0,0,0)',
      bordercolor: border,
      borderwidth: 0,
      font: { size: 10.5, color: text },
      orientation: 'h',
      itemclick: 'toggleothers',
      itemdoubleclick: 'toggle',
    },
    bargap: 0.3,
    bargroupgap: 0.08,
    width: undefined,
    height: undefined,
  };
});

const MERGE_KEYS = ['xaxis', 'yaxis', 'hoverlabel', 'font', 'legend', 'margin', 'title'] as const;

function mergeLayout(base: Record<string, unknown>, override?: unknown): Record<string, unknown> {
  if (!override || typeof override !== 'object') return base;
  const merged: Record<string, unknown> = { ...base, ...(override as Record<string, unknown>) };
  for (const key of MERGE_KEYS) {
    const b = base[key];
    const o = (override as Record<string, unknown>)[key];
    if (b && o && typeof b === 'object' && typeof o === 'object' && !Array.isArray(b) && !Array.isArray(o)) {
      merged[key] = { ...(b as Record<string, unknown>), ...(o as Record<string, unknown>) };
    }
  }
  return merged;
}

function getChartSpec() {
  if (props.chart && props.chart.data) {
    return {
      data: props.chart.data,
      layout: mergeLayout(defaultLayout.value, props.chart.layout),
    };
  }
  if (props.data && props.data.length > 0) {
    return { data: props.data, layout: mergeLayout(defaultLayout.value, props.layout) };
  }
  return null;
}

let renderTimer: number | null = null;
let lastDataHash: string | null = null;

function computeDataHash(spec: { data: unknown[]; layout: unknown }): string {
  try {
    return JSON.stringify(spec.data);
  } catch {
    return '';
  }
}

async function renderChart(force = false) {
  if (!chartContainer.value) return;
  const spec = getChartSpec();
  if (!spec) {
    isLoaded.value = false;
    return;
  }

  const currentDataHash = computeDataHash(spec);
  if (!force && isLoaded.value && lastDataHash === currentDataHash) {
    return;
  }

  try {
    const Plotly = await loadPlotly();
    hasError.value = false;

    const rect = chartContainer.value.getBoundingClientRect();
    const layout = {
      ...spec.layout,
      width: rect.width,
      height: rect.height || 360,
    };

    const config = {
      responsive: false,
      displaylogo: false,
      displayModeBar: false,
      ...props.config,
    };

    if (lastDataHash !== null && isLoaded.value) {
      await Plotly.react(chartContainer.value, spec.data, layout, config);
    } else {
      await Plotly.newPlot(chartContainer.value, spec.data, layout, config);
    }

    isLoaded.value = true;
    lastDataHash = currentDataHash;
  } catch (e) {
    console.error('Failed to render Plotly chart:', e);
    hasError.value = true;
    isLoaded.value = false;
  }
}

function handleWindowResize() {
  if (renderTimer) clearTimeout(renderTimer);
  renderTimer = window.setTimeout(() => {
    renderChart(true);
  }, 250);
}

watch(() => [props.data, props.chart, props.layout], () => {
  if (renderTimer) clearTimeout(renderTimer);
  renderTimer = window.setTimeout(() => {
    renderChart(false);
  }, 150);
}, { deep: true });

watch(theme, () => {
  lastDataHash = null;
  nextTick(() => renderChart(true));
});

onMounted(() => {
  renderChart(true);
  window.addEventListener('resize', handleWindowResize);
});

onBeforeUnmount(() => {
  if (renderTimer) clearTimeout(renderTimer);
  window.removeEventListener('resize', handleWindowResize);
  if (chartContainer.value && window.Plotly) {
    window.Plotly.purge(chartContainer.value);
  }
});
</script>

<template>
  <div class="plotly-chart-wrapper">
    <div v-if="title" class="chart-header">
      <div class="chart-title">
        <span class="chart-title-mark"></span>
        <span>{{ title }}</span>
      </div>
    </div>
    <div ref="chartContainer" class="plotly-chart-container" :style="style">
      <div v-if="!isLoaded && !hasError" class="plotly-loading">
        <div class="loading-spinner"></div>
        <span class="loading-text">加载图表...</span>
      </div>
      <div v-else-if="hasError" class="plotly-error">
        <Icons name="alert-triangle" :size="24" />
        <span>图表加载失败</span>
        <button class="btn btn-sm btn-secondary" @click="renderChart(true)">重试</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.plotly-chart-wrapper {
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.chart-header {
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

.plotly-chart-container {
  position: relative;
  width: 100%;
  min-width: 0;
  overflow: visible;
}

.plotly-loading,
.plotly-error {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-secondary);
  background: var(--bg-card);
  border-radius: var(--radius-md);
  z-index: 2;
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

.plotly-error {
  color: var(--color-danger);
}
</style>

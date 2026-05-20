<template>
  <div class="page-container">
    <h1 class="page-header">
      <span class="page-header-icon">
        <Icons name="calendar" :size="20" />
      </span>
      月度收益分析
    </h1>

    <div class="controls">
      <div class="control-group">
        <label>策略</label>
        <select v-model="strategy" @change="loadData">
          <option value="ma_cross">MA均线交叉</option>
          <option value="rsi">RSI超买超卖</option>
          <option value="grid">网格交易</option>
        </select>
      </div>
      <div class="control-group">
        <label>天数</label>
        <input type="number" v-model.number="days" min="30" max="365" @change="loadData" />
      </div>
      <button class="btn btn-primary" @click="loadData" :disabled="loading">
        <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
        <Icons v-else name="zap" :size="16" />
        {{ loading ? '加载中...' : '加载数据' }}
      </button>
    </div>

    <div v-if="error" class="error-state">
      <Icons name="alert-triangle" :size="24" class="error-state-icon" />
      <div class="error-state-title">加载失败</div>
      <div class="error-state-desc">{{ error }}</div>
      <button class="btn btn-primary" @click="loadData">
        <Icons name="refresh-cw" :size="16" />
        重试
      </button>
    </div>

    <div v-else-if="chartData">
      <div class="metrics-row">
        <MetricCard label="总收益率" :value="metrics.totalReturn" type="percent" />
        <MetricCard label="最大月收益" :value="metrics.maxReturn" type="percent" positive />
        <MetricCard label="最大月亏损" :value="metrics.minReturn" type="percent" :positive="false" />
        <MetricCard label="盈利月份占比" :value="metrics.winRate" type="percent" />
      </div>

      <div class="chart-box">
        <QuantChart :chartData="chartData" title="月度收益热力图" height="500px" :loading="loading" />
      </div>
    </div>

    <div v-else-if="!loading" class="empty-state">
      <Icons name="calendar" :size="48" class="empty-state-icon" />
      <div class="empty-state-title">暂无月度收益数据</div>
      <div class="empty-state-desc">选择策略并点击加载数据</div>
      <button class="btn btn-primary" @click="loadData">
        <Icons name="zap" :size="16" />
        开始加载
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onUnmounted } from 'vue';
import QuantChart from '@components/QuantChart.vue';
import MetricCard from '@components/MetricCard.vue';
import Icons from '@components/Icons.vue';
import { chartApi } from '@shared/chartApi';
import type { ChartData } from '@shared/types';

const strategy = ref('ma_cross');
const days = ref(180);
const loading = ref(false);
const error = ref<string | null>(null);
const chartData = ref<ChartData | null>(null);
const abortController = new AbortController();

const metrics = ref({
  totalReturn: 0,
  maxReturn: 0,
  minReturn: 0,
  winRate: 0,
});

onUnmounted(() => {
  abortController.abort();
});

async function loadData() {
  loading.value = true;
  error.value = null;
  try {
    const res = await chartApi.getMonthlyHeatmap({
      strategy_id: strategy.value,
      days: days.value,
    }, abortController.signal);
    chartData.value = res.data as ChartData;
    computeMetrics(res.data as ChartData);
  } catch (e) {
    console.error('月度收益加载失败:', e);
    error.value = e instanceof Error ? e.message : '未知错误';
    chartData.value = null;
  } finally {
    loading.value = false;
  }
}

function computeMetrics(data: ChartData) {
  const series = data.series?.[0];
  if (!series?.data) return;

  const values = series.data.map((d: Record<string, unknown>) => Number(d.value) || 0);
  if (values.length === 0) return;

  const positiveCount = values.filter(v => v > 0).length;
  metrics.value = {
    totalReturn: parseFloat(values.reduce((a, b) => a + b, 0).toFixed(2)),
    maxReturn: parseFloat(Math.max(...values).toFixed(2)),
    minReturn: parseFloat(Math.min(...values).toFixed(2)),
    winRate: parseFloat(((positiveCount / values.length) * 100).toFixed(1)),
  };
}
</script>

<style scoped>
.spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 48px 24px;
  text-align: center;
  background: var(--bg-card);
  border: 1px solid var(--color-danger-subtle);
  border-radius: var(--radius-lg);
}

.error-state-icon {
  color: var(--color-danger);
  margin-bottom: 16px;
}

.error-state-title {
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary);
  margin-bottom: 8px;
}

.error-state-desc {
  font-size: 14px;
  color: var(--text-secondary);
  margin-bottom: 20px;
}
</style>

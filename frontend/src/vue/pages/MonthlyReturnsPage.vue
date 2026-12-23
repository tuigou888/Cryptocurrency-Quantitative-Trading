<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="calendar" :size="21" />
        </span>
        <div>
          <h1 class="page-title">月度收益分析</h1>
          <p class="page-subtitle">按月度查看 OKX 账户或策略回测收益分布与胜率</p>
        </div>
      </div>
    </header>

    <div class="controls">
      <div class="control-group">
        <label for="monthly-source">数据来源</label>
        <select id="monthly-source" v-model="sourceMode" @change="loadData">
          <option value="account">OKX 实际账户</option>
          <option value="backtest">策略回测 (OKX 行情)</option>
        </select>
      </div>
      <div v-if="sourceMode === 'backtest'" class="control-group">
        <label for="monthly-strategy">策略</label>
        <select id="monthly-strategy" v-model="strategy" @change="loadData">
          <option value="ma_cross">MA均线交叉</option>
          <option value="rsi">RSI超买超卖</option>
          <option value="grid">网格交易</option>
          <option value="macd">MACD指标</option>
        </select>
      </div>
      <div class="control-group">
        <label for="monthly-days">统计天数</label>
        <input id="monthly-days" type="number" v-model.number="days" min="1" max="365" @change="loadData" />
      </div>
      <button class="btn btn-primary" @click="loadData" :disabled="loading">
        <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
        <Icons v-else name="zap" :size="16" />
        {{ loading ? '加载中...' : '加载数据' }}
      </button>
    </div>

    <div v-if="error" class="error-state">
      <Icons name="alert-triangle" :size="26" class="error-state-icon" />
      <div class="error-state-title">加载失败</div>
      <div class="error-state-desc">{{ error }}</div>
      <button class="btn btn-primary" @click="loadData">
        <Icons name="refresh-cw" :size="15" />
        重试
      </button>
    </div>

    <template v-else-if="chartData">
      <div v-if="sourceText" class="source-note">数据来源：{{ sourceText }}</div>
      <div v-if="chartData.insufficient_data" class="empty-state">
        <Icons name="calendar" :size="26" class="empty-state-icon" />
        <div class="empty-state-title">账户月度数据不足</div>
        <div class="empty-state-desc">需要同一月份内至少 2 个 OKX 实际账户权益快照，请先在概览/实时交易页加载账户并稍后再试。</div>
      </div>
      <template v-else>
        <div class="metrics-row">
          <MetricCard
            label="总收益率"
            :value="metrics.totalReturn"
            type="percent"
            :tone="signTone(metrics.totalReturn)"
            hint="各月收益累计"
          />
          <MetricCard
            label="最大月收益"
            :value="metrics.maxReturn"
            type="percent"
            tone="positive"
            hint="单月最佳表现"
          />
          <MetricCard
            label="最大月亏损"
            :value="metrics.minReturn"
            type="percent"
            tone="negative"
            hint="单月最差表现"
          />
          <MetricCard
            label="盈利月份占比"
            :value="metrics.winRate"
            type="percent"
            hint="正收益月份比例"
          />
        </div>

        <div class="charts-row">
          <div class="chart-box chart-full">
            <QuantChart :chartData="chartData" title="月度收益热力图" height="480px" :loading="loading" />
          </div>
        </div>
      </template>
    </template>

    <div v-else-if="!loading" class="empty-state">
      <Icons name="calendar" :size="26" class="empty-state-icon" />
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
import { computed, ref, onMounted, onUnmounted } from 'vue';
import QuantChart from '@components/QuantChart.vue';
import MetricCard from '@components/MetricCard.vue';
import Icons from '@components/Icons.vue';
import { chartApi } from '@shared/chartApi';
import type { HeatmapChartData } from '@shared/types';

const strategy = ref('ma_cross');
const days = ref(180);
const sourceMode = ref<'account' | 'backtest'>('account');
const loading = ref(false);
const error = ref<string | null>(null);
const chartData = ref<HeatmapChartData | null>(null);
const abortController = new AbortController();

const metrics = ref({
  totalReturn: 0,
  maxReturn: 0,
  minReturn: 0,
  winRate: 0,
});

const sourceText = computed(() => {
  const s = chartData.value?.source;
  if (!s) return '';
  if (s.type === 'account') {
    const parts = [`${s.exchange_name || 'OKX'} 实际账户`];
    if (s.config_name) parts.push(s.config_name);
    if (s.snapshots) parts.push(`${s.snapshots} 个权益快照`);
    if (s.fetched_at) parts.push(`读取于 ${s.fetched_at.slice(0, 19).replace('T', ' ')}`);
    return parts.join(' · ');
  }
  const parts: string[] = [];
  if (s.exchange_name) parts.push(`${s.exchange_name} 公共历史行情 API`);
  if (s.symbol) parts.push(s.symbol);
  if (s.timeframe) parts.push(s.timeframe);
  if (s.bars) parts.push(`${s.bars} 根 K 线`);
  if (s.start && s.end) {
    parts.push(`${s.start.slice(0, 16).replace('T', ' ')} ~ ${s.end.slice(0, 16).replace('T', ' ')}`);
  }
  parts.push('回测为模拟撮合');
  return parts.join(' · ');
});

onUnmounted(() => {
  abortController.abort();
});

function signTone(value: number): 'positive' | 'negative' | 'default' {
  if (value === 0) return 'default';
  return value > 0 ? 'positive' : 'negative';
}

async function loadData() {
  loading.value = true;
  error.value = null;
  try {
    const res = sourceMode.value === 'account'
      ? await chartApi.getAccountMonthly({ days: days.value }, abortController.signal)
      : await chartApi.getMonthlyHeatmap({
        strategy_id: strategy.value,
        days: days.value,
      }, abortController.signal);
    chartData.value = res.data as HeatmapChartData;
    computeMetrics(chartData.value);
  } catch (e) {
    console.error('月度收益加载失败:', e);
    error.value = e instanceof Error ? e.message : '未知错误';
    chartData.value = null;
  } finally {
    loading.value = false;
  }
}

function computeMetrics(data: HeatmapChartData) {
  const series = data.series?.[0];
  const values = (series?.data || []).map((d) => Number(d.value) || 0);
  if (values.length === 0) {
    metrics.value = { totalReturn: 0, maxReturn: 0, minReturn: 0, winRate: 0 };
    return;
  }

  const positiveCount = values.filter(v => v > 0).length;
  metrics.value = {
    totalReturn: parseFloat(values.reduce((a, b) => a + b, 0).toFixed(2)),
    maxReturn: parseFloat(Math.max(...values).toFixed(2)),
    minReturn: parseFloat(Math.min(...values).toFixed(2)),
    winRate: parseFloat(((positiveCount / values.length) * 100).toFixed(1)),
  };
}

onMounted(() => { loadData(); });
</script>

<style scoped>
.source-note {
  margin-bottom: 14px;
  padding: 10px 14px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--bg-card);
  color: var(--text-secondary);
  font-size: 12px;
  line-height: 1.6;
}
</style>

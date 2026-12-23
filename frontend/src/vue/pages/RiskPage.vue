<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="shield-alert" :size="21" />
        </span>
        <div>
          <h1 class="page-title">风险分析</h1>
          <p class="page-subtitle">VaR、波动率与回撤风险评估</p>
        </div>
      </div>
    </header>

    <div class="controls">
      <div class="control-group">
        <label for="risk-source">数据来源</label>
        <select id="risk-source" v-model="sourceMode" @change="loadData">
          <option value="account">OKX 实际账户</option>
          <option value="backtest">策略回测 (OKX 行情)</option>
        </select>
      </div>
      <div v-if="sourceMode === 'backtest'" class="control-group">
        <label for="risk-strategy">策略</label>
        <select id="risk-strategy" v-model="strategy" @change="loadData">
          <option value="ma_cross">MA均线交叉</option>
          <option value="rsi">RSI超买超卖</option>
          <option value="grid">网格交易</option>
          <option value="macd">MACD指标</option>
        </select>
      </div>
      <div class="control-group">
        <label for="risk-days">统计天数</label>
        <input id="risk-days" type="number" v-model.number="days" min="1" max="365" @change="loadData" />
      </div>
      <button class="btn btn-primary" @click="loadData" :disabled="loading">
        <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
        <Icons v-else name="zap" :size="16" />
        {{ loading ? '加载中...' : '重新计算' }}
      </button>
    </div>

    <div v-if="loading" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载风险数据中...</p>
    </div>

    <template v-else-if="chartData">
      <div v-if="sourceText" class="source-note">数据来源：{{ sourceText }}</div>
      <div v-if="chartData.insufficient_data" class="empty-state">
        <Icons name="shield-alert" :size="26" class="empty-state-icon" />
        <div class="empty-state-title">账户权益数据不足</div>
        <div class="empty-state-desc">需要至少 2 个 OKX 实际账户权益快照，请先在概览/实时交易页加载账户并稍后再试。</div>
      </div>
      <template v-else>
        <div class="metrics-row">
          <MetricCard
            label="VaR 95%"
            :value="chartData.summary.var_95"
            type="percent"
            tone="negative"
            :hint="riskHint"
          />
          <MetricCard
            label="CVaR 95%"
            :value="chartData.summary.cvar_95"
            type="percent"
            tone="negative"
            hint="尾部条件期望损失"
          />
          <MetricCard
            label="波动率"
            :value="chartData.summary.volatility"
            type="percent"
            :hint="volatilityHint"
          />
          <MetricCard
            label="最大回撤"
            :value="chartData.summary.max_drawdown_pct"
            type="percent"
            tone="negative"
            hint="峰值到谷底最大跌幅"
          />
        </div>

        <div v-if="chartData.equity_chart" class="charts-row">
          <div class="chart-box chart-full">
            <QuantChart :chartData="chartData.equity_chart" title="账户权益曲线" height="360px" :loading="loading" />
          </div>
        </div>

        <div class="charts-row">
          <div class="chart-box chart-full">
            <QuantChart :chartData="chartData.drawdown_chart" title="回撤走势" height="360px" :loading="loading" />
          </div>
        </div>

        <div class="charts-row">
          <div class="chart-box">
            <QuantChart :chartData="chartData.rolling_sharpe_chart" title="滚动夏普" height="350px" :loading="loading" />
          </div>
          <div class="chart-box">
            <QuantChart :chartData="chartData.return_dist_chart" title="收益分布" height="350px" :loading="loading" />
          </div>
        </div>

        <div class="page-section">
          <h2 class="page-section-title">
            <Icons name="bar-chart" :size="17" />
            风险指标
          </h2>
          <div class="info-grid">
            <div v-for="m in chartData.risk_metrics" :key="m.metric" class="info-row">
              <span class="info-label">{{ m.metric }}</span>
              <span class="info-value" :class="String(m.value).startsWith('-') ? 'negative' : ''">
                {{ m.value }}
              </span>
            </div>
          </div>
        </div>
      </template>
    </template>

    <div v-else class="empty-state">
      <Icons name="shield-alert" :size="26" class="empty-state-icon" />
      <div class="empty-state-title">无法加载风险数据</div>
      <div class="empty-state-desc">{{ loadError }}</div>
      <button class="btn btn-primary" @click="loadData">
        <Icons name="refresh-cw" :size="15" />
        重试
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import QuantChart from '@components/QuantChart.vue';
import Icons from '@components/Icons.vue';
import { chartApi } from '@shared/chartApi';
import type { RiskResponse } from '@shared/types';

const chartData = ref<RiskResponse | null>(null);
const loading = ref(true);
const loadError = ref('');
const sourceMode = ref<'account' | 'backtest'>('account');
const strategy = ref('ma_cross');
const days = ref(60);
const abortController = new AbortController();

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

const riskHint = computed(() => {
  const period = chartData.value?.summary.period_label;
  return period ? `每${period}收益率 95% 分位` : '95% 置信度单期最大损失';
});

const volatilityHint = computed(() => {
  const period = chartData.value?.summary.period_label;
  return period ? `按${period}快照年化` : '年化波动率';
});

onUnmounted(() => {
  abortController.abort();
});

async function loadData() {
  loading.value = true;
  loadError.value = '';
  try {
    const res = sourceMode.value === 'account'
      ? await chartApi.getAccountRisk({ days: days.value }, abortController.signal)
      : await chartApi.getRisk({ strategy_id: strategy.value, days: days.value }, abortController.signal);
    chartData.value = res.data as RiskResponse;
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '加载失败，请稍后重试。';
    console.error(e);
    chartData.value = null;
  } finally {
    loading.value = false;
  }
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

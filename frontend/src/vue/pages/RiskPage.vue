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

    <div v-if="loading" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载风险数据中...</p>
    </div>

    <template v-else-if="chartData">
      <div class="metrics-row">
        <MetricCard
          label="VaR 95%"
          :value="chartData.summary.var_95"
          type="percent"
          tone="negative"
          hint="95% 置信度单日最大损失"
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
          hint="年化波动率"
        />
        <MetricCard
          label="最大回撤"
          :value="chartData.summary.max_drawdown_pct"
          type="percent"
          tone="negative"
          hint="峰值到谷底最大跌幅"
        />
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
import { ref, onMounted, onUnmounted } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import QuantChart from '@components/QuantChart.vue';
import Icons from '@components/Icons.vue';
import { chartApi } from '@shared/chartApi';
import type { RiskResponse } from '@shared/types';

const chartData = ref<RiskResponse | null>(null);
const loading = ref(true);
const loadError = ref('');
const abortController = new AbortController();

onUnmounted(() => {
  abortController.abort();
});

async function loadData() {
  loading.value = true;
  loadError.value = '';
  try {
    const res = await chartApi.getRisk({}, abortController.signal);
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

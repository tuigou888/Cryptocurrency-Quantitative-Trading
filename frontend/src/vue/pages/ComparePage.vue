<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="bar-chart" :size="21" />
        </span>
        <div>
          <h1 class="page-title">交易分析</h1>
          <p class="page-subtitle">对比多策略收益、风险与交易质量</p>
        </div>
      </div>
    </header>

    <div v-if="loading" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载对比数据中...</p>
    </div>

    <template v-else-if="chartData">
      <div class="metrics-row">
        <MetricCard
          v-for="s in chartData.compare_list"
          :key="s.id"
          :label="s.name"
          :value="s.total_return_pct"
          type="percent"
          :tone="signTone(s.total_return_pct)"
          :hint="`夏普 ${s.sharpe_ratio} · 胜率 ${s.win_rate}% · 回撤 ${s.max_drawdown_pct}%`"
        />
      </div>

      <div class="charts-row">
        <div class="chart-box">
          <QuantChart :chartData="chartData.return_bar" title="收益率对比" height="340px" :loading="loading" />
        </div>
        <div class="chart-box">
          <QuantChart :chartData="chartData.sharpe_bar" title="夏普比率对比" height="340px" :loading="loading" />
        </div>
      </div>

      <div class="charts-row">
        <div class="chart-box chart-full">
          <QuantChart :chartData="chartData.equity_lines" title="权益曲线对比" height="420px" :loading="loading" />
        </div>
      </div>

      <div class="charts-row">
        <div class="chart-box">
          <QuantChart :chartData="chartData.winrate_bar" title="胜率对比" height="340px" :loading="loading" />
        </div>
        <div class="chart-box">
          <QuantChart :chartData="chartData.mdd_bar" title="最大回撤对比" height="340px" :loading="loading" />
        </div>
      </div>

      <div class="page-section">
        <h2 class="page-section-title">
          <Icons name="bar-chart" :size="17" />
          策略对比详情
        </h2>
        <div class="table-wrapper">
          <table class="data-table compare-table">
            <thead>
              <tr>
                <th>策略</th>
                <th class="num">收益率</th>
                <th class="num">夏普</th>
                <th class="num">回撤</th>
                <th class="num">胜率</th>
                <th class="num">盈利因子</th>
                <th class="num">交易次数</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in chartData.compare_list" :key="s.id">
                <td class="font-medium">{{ s.name }}</td>
                <td class="font-mono num" :class="s.total_return_pct >= 0 ? 'positive' : 'negative'">
                  {{ s.total_return_pct }}%
                </td>
                <td class="font-mono num">{{ s.sharpe_ratio }}</td>
                <td class="font-mono num negative">{{ s.max_drawdown_pct }}%</td>
                <td class="font-mono num">{{ s.win_rate }}%</td>
                <td class="font-mono num">{{ s.profit_factor ?? '--' }}</td>
                <td class="font-mono num">{{ s.total_trades }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <div v-else class="empty-state">
      <Icons name="bar-chart" :size="26" class="empty-state-icon" />
      <div class="empty-state-title">无法加载对比数据</div>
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
import type { CompareResponse } from '@shared/types';

const chartData = ref<CompareResponse | null>(null);
const loading = ref(true);
const loadError = ref('');
const abortController = new AbortController();

onUnmounted(() => {
  abortController.abort();
});

function signTone(value: number): 'positive' | 'negative' {
  return value >= 0 ? 'positive' : 'negative';
}

async function loadData() {
  loading.value = true;
  loadError.value = '';
  try {
    const res = await chartApi.getCompare({}, abortController.signal);
    chartData.value = res.data as CompareResponse;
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
.compare-table {
  min-width: 680px;
}
</style>

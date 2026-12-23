<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="chart-line" :size="21" />
        </span>
        <div>
          <h1 class="page-title">回测分析</h1>
          <p class="page-subtitle">配置策略参数，运行事件驱动回测并查看完整绩效</p>
        </div>
      </div>
    </header>

    <div class="controls">
      <div class="control-group">
        <label for="backtest-strategy">策略</label>
        <select id="backtest-strategy" v-model="strategy" @change="onStrategyChange">
          <option value="ma_cross">MA均线交叉</option>
          <option value="rsi">RSI超买超卖</option>
          <option value="grid">网格交易</option>
          <option value="macd">MACD指标</option>
        </select>
      </div>
      <div class="control-group">
        <label for="backtest-days">天数</label>
        <input id="backtest-days" type="number" v-model.number="days" min="7" max="365" />
      </div>
      <div class="control-group">
        <label for="backtest-capital">资金 (USDT)</label>
        <input id="backtest-capital" type="number" v-model.number="capital" min="100" />
      </div>
      <button class="btn btn-primary run-btn" @click="loadBundle" :disabled="loading">
        <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
        <Icons v-else name="zap" :size="16" />
        {{ loading ? '运行中...' : '运行回测' }}
      </button>
    </div>

    <div v-if="currentParams.length" class="params-row">
      <span class="params-title">策略参数</span>
      <div v-for="p in currentParams" :key="p.key" class="param-item">
        <label :for="`param-${p.key}`">{{ p.label }}</label>
        <input
          :id="`param-${p.key}`"
          :type="p.type"
          v-model.number="params[p.key]"
          :min="p.min"
          :max="p.max"
          :step="p.step || 1"
        />
      </div>
    </div>

    <div v-if="bundle">
      <div v-if="sourceText" class="source-note">
        数据来源：{{ sourceText }}（OKX 真实历史行情，回测为模拟撮合，不代表实盘账户收益）
      </div>
      <div class="metrics-row">
        <MetricCard
          label="总收益率"
          :value="bundle.metrics?.total_return_pct"
          type="percent"
          :tone="signTone(bundle.metrics?.total_return_pct)"
        />
        <MetricCard
          label="夏普比率"
          :value="bundle.metrics?.sharpe_ratio"
          :tone="signTone(bundle.metrics?.sharpe_ratio)"
        />
        <MetricCard
          label="最大回撤"
          :value="bundle.metrics?.max_drawdown_pct"
          type="percent"
          tone="negative"
        />
        <MetricCard label="胜率" :value="bundle.metrics?.win_rate" type="percent" />
        <MetricCard
          label="盈利因子"
          :value="bundle.metrics?.profit_factor ?? '--'"
          :tone="profitFactorTone"
        />
      </div>

      <div class="charts-row">
        <div class="chart-box chart-full">
          <QuantChart :chartData="bundle.kline" title="OKX 真实历史 K 线" height="360px" :loading="loading" />
        </div>
      </div>

      <div class="charts-row">
        <div class="chart-box chart-full">
          <QuantChart :chartData="bundle.equity_curve" title="权益曲线" height="380px" :loading="loading" />
        </div>
      </div>

      <div class="charts-row">
        <div class="chart-box">
          <QuantChart :chartData="bundle.drawdown" title="回撤曲线" height="350px" :loading="loading" />
        </div>
        <div class="chart-box">
          <QuantChart :chartData="bundle.pnl_distribution" title="盈亏分布" height="350px" :loading="loading" />
        </div>
      </div>

      <div class="charts-row">
        <div class="chart-box chart-full">
          <QuantChart :chartData="bundle.monthly_heatmap" title="月度收益热力图" height="360px" :loading="loading" />
        </div>
      </div>

      <div v-if="bundle.trades && bundle.trades.length > 0" class="page-section">
        <h2 class="page-section-title">
          <Icons name="bar-chart" :size="17" />
          交易记录
          <span class="badge badge-neutral">{{ bundle.trades.length }} 笔</span>
        </h2>
        <div class="table-wrapper">
          <table class="data-table trade-table">
            <thead>
              <tr>
                <th>入场时间</th>
                <th>出场时间</th>
                <th class="center">方向</th>
                <th class="num">入场价</th>
                <th class="num">出场价</th>
                <th class="num">手续费</th>
                <th class="num">盈亏(扣费)</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in bundle.trades" :key="t.id">
                <td class="time-cell">{{ t.entry_time }}</td>
                <td class="time-cell">{{ t.exit_time }}</td>
                <td class="center">
                  <span class="direction-badge" :class="t.side">
                    {{ t.side === 'long' ? '多' : '空' }}
                  </span>
                </td>
                <td class="font-mono num">${{ formatNumber(t.entry_price) }}</td>
                <td class="font-mono num">${{ formatNumber(t.exit_price) }}</td>
                <td class="font-mono num">{{ t.commission != null ? '$' + t.commission.toFixed(2) : '--' }}</td>
                <td class="font-mono num" :class="t.pnl >= 0 ? 'positive' : 'negative'">
                  {{ formatPnl(t.pnl) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div v-else-if="!loading" class="empty-state">
      <Icons name="chart-line" :size="26" class="empty-state-icon" />
      <div class="empty-state-title">{{ loadError ? '回测失败' : '开始回测' }}</div>
      <div class="empty-state-desc">{{ loadError || '选择策略参数并点击运行回测按钮' }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onUnmounted, computed } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import QuantChart from '@components/QuantChart.vue';
import Icons from '@components/Icons.vue';
import { chartApi } from '@shared/chartApi';
import type { BundleResponse } from '@shared/types';

const STRATEGY_PARAMS: Record<string, Array<{ key: string; label: string; type: string; min?: number; max?: number; step?: number }>> = {
  ma_cross: [
    { key: 'fast_period', label: '快速均线周期', type: 'number', min: 5, max: 50 },
    { key: 'slow_period', label: '慢速均线周期', type: 'number', min: 20, max: 100 },
  ],
  rsi: [
    { key: 'period', label: 'RSI周期', type: 'number', min: 7, max: 21 },
    { key: 'oversold', label: '超卖阈值', type: 'number', min: 20, max: 40 },
    { key: 'overbought', label: '超买阈值', type: 'number', min: 60, max: 80 },
  ],
  grid: [
    { key: 'grid_num', label: '网格数量', type: 'number', min: 5, max: 20 },
    { key: 'grid_range_pct', label: '价格范围%', type: 'number', step: 0.01, min: 0.01, max: 0.2 },
  ],
  macd: [
    { key: 'fast_period', label: '快线周期', type: 'number', min: 2, max: 50 },
    { key: 'slow_period', label: '慢线周期', type: 'number', min: 3, max: 100 },
    { key: 'signal_period', label: '信号周期', type: 'number', min: 2, max: 50 },
  ],
};

const DEFAULT_PARAMS: Record<string, Record<string, number>> = {
  ma_cross: { fast_period: 10, slow_period: 30 },
  rsi: { period: 14, oversold: 30, overbought: 70 },
  grid: { grid_num: 10, grid_range_pct: 0.1 },
  macd: { fast_period: 12, slow_period: 26, signal_period: 9 },
};

const strategy = ref('ma_cross');
const params = ref<Record<string, number>>(DEFAULT_PARAMS.ma_cross);
const loading = ref(false);
const bundle = ref<BundleResponse | null>(null);
const days = ref(60);
const capital = ref(10000);
const loadError = ref('');
const abortController = new AbortController();

onUnmounted(() => {
  abortController.abort();
});

const currentParams = computed(() => STRATEGY_PARAMS[strategy.value] || []);

const sourceText = computed(() => {
  const s = bundle.value?.source;
  if (!s) return '';
  const parts: string[] = [];
  if (s.exchange_name) parts.push(`${s.exchange_name} 公共历史行情 API`);
  if (s.symbol) parts.push(s.symbol);
  if (s.timeframe) parts.push(s.timeframe);
  if (s.bars) parts.push(`${s.bars} 根 K 线`);
  if (s.start && s.end) {
    parts.push(`${s.start.slice(0, 16).replace('T', ' ')} ~ ${s.end.slice(0, 16).replace('T', ' ')}`);
  }
  return parts.join(' · ');
});

const profitFactorTone = computed<'positive' | 'negative' | 'default'>(() => {
  const pf = bundle.value?.metrics?.profit_factor;
  if (pf == null) return 'default';
  return pf >= 1 ? 'positive' : 'negative';
});

function signTone(value: number | null | undefined): 'positive' | 'negative' | 'default' {
  if (value == null) return 'default';
  return value >= 0 ? 'positive' : 'negative';
}

function onStrategyChange() {
  params.value = { ...DEFAULT_PARAMS[strategy.value] };
}

function formatNumber(num: number | null | undefined): string {
  return num != null ? num.toLocaleString('en-US') : '--';
}

function formatPnl(pnl: number | null | undefined): string {
  if (pnl == null) return '--';
  const sign = pnl >= 0 ? '+' : '-';
  return `${sign}$${Math.abs(pnl).toFixed(2)}`;
}

async function loadBundle() {
  loading.value = true;
  loadError.value = '';
  try {
    const res = await chartApi.getBundle({
      strategy_id: strategy.value,
      days: days.value,
      capital: capital.value,
      params: JSON.stringify(params.value),
    }, abortController.signal);
    bundle.value = res.data as BundleResponse;
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : '加载失败，请稍后重试。';
    console.error('回测失败:', e);
    bundle.value = null;
  } finally {
    loading.value = false;
  }
}
</script>

<style scoped>
.run-btn {
  margin-left: auto;
}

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

.trade-table {
  min-width: 720px;
}

.trade-table th.center,
.trade-table td.center {
  text-align: center;
}

.trade-table td.time-cell {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--text-muted);
}

.direction-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 30px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.5;
}

.direction-badge.long {
  background: var(--color-success-subtle);
  color: var(--color-success);
  border: 1px solid rgba(63, 185, 80, 0.22);
}

.direction-badge.short {
  background: var(--color-danger-subtle);
  color: var(--color-danger);
  border: 1px solid rgba(248, 81, 73, 0.22);
}

@media (max-width: 860px) {
  .run-btn {
    margin-left: 0;
  }
}
</style>

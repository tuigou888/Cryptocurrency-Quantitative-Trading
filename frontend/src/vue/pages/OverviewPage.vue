<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="chart-line" :size="21" />
        </span>
        <div>
          <h1 class="page-title">概览</h1>
          <p class="page-subtitle">账户收益、仓位分布与当前持仓</p>
        </div>
      </div>
      <div v-if="summary" class="header-meta">
        <span class="run-pill" :class="summary.running ? 'is-running' : 'is-stopped'">
          <span class="run-pill-dot"></span>
          {{ summary.running ? '自动交易运行中' : '自动交易未运行' }}
        </span>
        <span v-if="lastUpdatedText" class="refresh-note">
          <Icons name="clock" :size="13" />
          更新于 {{ lastUpdatedText }}
        </span>
      </div>
    </header>

    <div v-if="loading && !summary" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载账户数据中...</p>
    </div>

    <template v-else-if="summary">
      <div v-if="summary.running || summary.config_id" class="account-strip">
        <div class="strip-item">
          <span class="strip-label">配置</span>
          <span class="strip-value">{{ summary.config_name || '-' }}</span>
        </div>
        <div class="strip-item">
          <span class="strip-label">交易所</span>
          <span class="strip-value">{{ summary.exchange || '-' }}</span>
        </div>
        <div class="strip-item">
          <span class="strip-label">策略</span>
          <span class="strip-value">{{ summary.strategy?.name || summary.strategy_id || '-' }}</span>
        </div>
        <div class="strip-item">
          <span class="strip-label">交易对</span>
          <span class="strip-value mono">{{ summary.symbol || '-' }}</span>
        </div>
        <div class="strip-item">
          <span class="strip-label">周期</span>
          <span class="strip-value mono">{{ summary.timeframe || '-' }}</span>
        </div>
        <div class="strip-item">
          <span class="strip-label">成交模式</span>
          <span class="strip-value">{{ tradeModeLabel }}</span>
        </div>
      </div>

      <div v-if="summary.error" class="alert alert-error">
        <Icons name="alert-triangle" :size="16" />
        <span>{{ summary.error }}</span>
      </div>

      <div class="metrics-row">
        <MetricCard
          label="账户总权益"
          :value="summary.account.total_equity"
          type="currency"
        />
        <MetricCard
          label="累计收益率"
          :value="summary.account.total_return_pct"
          type="percent"
          :tone="signTone(summary.account.total_return_pct)"
        />
        <MetricCard
          label="当日盈亏"
          :value="summary.account.today_pnl"
          type="currency"
          :tone="signTone(summary.account.today_pnl)"
          :delta="summary.account.today_return_pct"
        />
        <MetricCard
          label="未实现盈亏"
          :value="summary.account.unrealized_pnl"
          type="currency"
          :tone="signTone(summary.account.unrealized_pnl)"
        />
        <MetricCard
          label="持仓占比"
          :value="summary.account.position_ratio"
          type="percent"
        />
      </div>

      <div class="metrics-row">
        <MetricCard label="可用余额" :value="summary.account.available_balance" type="currency" />
        <MetricCard label="持仓市值" :value="summary.account.position_value" type="currency" />
        <MetricCard
          label="胜率"
          :value="summary.metrics.win_rate"
          type="percent"
          :hint="`已平仓 ${summary.metrics.closed_trades} 笔 · 手续费 $${Number(summary.metrics.fees || 0).toFixed(2)}`"
        />
        <MetricCard
          label="最大回撤"
          :value="summary.metrics.max_drawdown_pct"
          type="percent"
          tone="negative"
        />
        <MetricCard
          label="夏普比率"
          :value="summary.metrics.sharpe_ratio"
          :tone="signTone(summary.metrics.sharpe_ratio)"
          :hint="summary.metrics.sharpe_ratio == null ? '快照不足' : ''"
        />
      </div>

      <template v-if="summary.has_data">
        <div class="charts-row">
          <div class="chart-box chart-full">
            <QuantChart
              :chartData="summary.equity_curve"
              title="账户权益曲线"
              height="340px"
              :loading="loading"
            />
          </div>
        </div>

        <div v-if="summary.drawdown" class="charts-row">
          <div class="chart-box chart-full">
            <QuantChart
              :chartData="summary.drawdown"
              title="账户回撤曲线"
              height="280px"
              :loading="loading"
            />
          </div>
        </div>

        <div class="page-section">
          <h2 class="page-section-title">
            <Icons name="pie-chart" :size="17" />
            当前持仓
            <span v-if="summary.positions.length" class="badge badge-neutral">
              {{ summary.positions.length }} 个
            </span>
          </h2>
          <div v-if="summary.positions.length" class="table-wrapper">
            <table class="data-table">
              <thead>
                <tr>
                  <th>交易对</th>
                  <th>方向</th>
                  <th class="num">数量</th>
                  <th class="num">入场价</th>
                  <th class="num">标记价</th>
                  <th class="num">未实现盈亏</th>
                  <th class="num">盈亏率</th>
                  <th class="num">持仓市值</th>
                  <th class="num">仓位占比</th>
                  <th>下单ID</th>
                  <th>下单时间</th>
                  <th>持仓时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="p in summary.positions" :key="p.symbol">
                  <td class="font-mono">{{ p.symbol }}</td>
                  <td>
                    <span class="side-badge" :class="p.side === 'long' ? 'buy' : 'sell'">
                      {{ p.side === 'long' ? '多' : '空' }}
                    </span>
                  </td>
                  <td class="font-mono num">{{ formatNumber(p.size) }}</td>
                  <td class="font-mono num">${{ formatNumber(p.entry_price) }}</td>
                  <td class="font-mono num">${{ formatNumber(p.mark_price) }}</td>
                  <td class="font-mono num" :class="signClass(p.unrealized_pnl)">
                    {{ formatSignedMoney(p.unrealized_pnl) }}
                  </td>
                  <td class="font-mono num" :class="signClass(p.unrealized_pnl_pct)">
                    {{ formatSignedPercent(p.unrealized_pnl_pct) }}
                  </td>
                  <td class="font-mono num">${{ formatNumber(p.position_value) }}</td>
                  <td class="font-mono num">{{ p.allocation_pct.toFixed(2) }}%</td>
                  <td class="font-mono order-id-cell" :title="p.order_id || ''">
                    {{ p.order_id || '--' }}
                  </td>
                  <td class="time-cell">{{ formatTime(p.opened_at) }}</td>
                  <td class="holding-cell" :title="p.opened_at ? `自 ${formatTime(p.opened_at)} 开出` : ''">
                    {{ formatHolding(p.opened_at) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty-inline">当前无持仓</div>
        </div>

        <div class="page-section">
          <h2 class="page-section-title">
            <Icons name="list" :size="17" />
            最近成交
            <span v-if="summary.trades.length" class="badge badge-neutral">
              {{ summary.trades.length }} 笔
            </span>
          </h2>
          <div v-if="summary.trades.length" class="table-wrapper">
            <table class="data-table">
              <thead>
                <tr>
                  <th>时间</th>
                  <th>方向</th>
                  <th>交易对</th>
                  <th class="num">价格</th>
                  <th class="num">数量</th>
                  <th class="num">手续费</th>
                  <th class="num">已实现盈亏(扣费)</th>
                  <th>模式</th>
                  <th>状态</th>
                  <th>原因</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="t in summary.trades" :key="t.id">
                  <td class="time-cell">{{ formatTime(t.time) }}</td>
                  <td>
                    <span class="side-badge" :class="t.side">{{ t.side.toUpperCase() }}</span>
                  </td>
                  <td class="font-mono">{{ t.symbol }}</td>
                  <td class="font-mono num">${{ formatNumber(t.price) }}</td>
                  <td class="font-mono num">{{ formatNumber(t.amount) }}</td>
                  <td class="font-mono num">{{ t.fee != null ? '$' + formatNumber(t.fee) : '--' }}</td>
                  <td class="font-mono num" :class="t.pnl != null ? signClass(t.pnl) : ''">
                    {{ t.pnl != null ? formatSignedMoney(t.pnl) : '--' }}
                  </td>
                  <td><span class="badge badge-neutral">{{ tradeRecordModeLabel(t.mode) }}</span></td>
                  <td>
                    <span class="badge" :class="tradeStatusClass(t.status)">
                      {{ tradeStatusLabel(t.status) }}
                    </span>
                  </td>
                  <td>{{ t.reason || '-' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-else class="empty-inline">暂无成交记录，启动自动交易后会在这里显示</div>
        </div>
      </template>

      <div v-else class="empty-state">
        <Icons name="activity" :size="26" class="empty-state-icon" />
        <div class="empty-state-title">暂无交易账户数据</div>
        <div class="empty-state-desc">
          请在「实时交易」页选择沙盒配置并启动自动交易，账户收益、仓位与持仓会显示在这里。
        </div>
        <router-link class="btn btn-primary" to="/live">
          <Icons name="zap" :size="15" />
          前往实时交易
        </router-link>
      </div>
    </template>

    <div v-else class="empty-state">
      <Icons name="alert-triangle" :size="26" class="empty-state-icon" />
      <div class="empty-state-title">无法加载数据</div>
      <div class="empty-state-desc">{{ loadError }}</div>
      <button class="btn btn-primary" @click="loadData()">
        <Icons name="refresh-cw" :size="15" />
        重试
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted, computed } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import QuantChart from '@components/QuantChart.vue';
import Icons from '@components/Icons.vue';
import { dashboardApi } from '@shared/api';
import {
  tradeModeLabel as tradeRecordModeLabel,
  tradeStatusClass,
  tradeStatusLabel,
} from '@shared/tradeDisplay';
import type { DashboardSummary } from '@shared/types';
import { formatHoldingDuration } from '@shared/duration';

const loading = ref(true);
const summary = ref<DashboardSummary | null>(null);
const loadError = ref('');
const lastUpdated = ref<Date | null>(null);
const nowTick = ref(Date.now());
const abortController = new AbortController();
let pollTimer: ReturnType<typeof setInterval> | null = null;
let tickTimer: ReturnType<typeof setInterval> | null = null;

function formatHolding(openedAt?: string | null): string {
  return formatHoldingDuration(openedAt, nowTick.value) ?? '--';
}

const tradeModeLabel = computed(() => {
  const s = summary.value;
  if (!s || s.dry_run == null) return '-';
  if (s.dry_run) return '本地模拟成交';
  return s.sandbox === false ? '实盘真实下单' : '模拟盘真实下单';
});

const lastUpdatedText = computed(() => {
  if (!lastUpdated.value) return '';
  return lastUpdated.value.toLocaleTimeString('zh-CN', { hour12: false });
});

function signTone(value: number | null | undefined): 'positive' | 'negative' | 'default' {
  if (value == null) return 'default';
  return value >= 0 ? 'positive' : 'negative';
}

function signClass(value: number | null | undefined): string {
  if (value == null) return '';
  if (value > 0) return 'positive';
  if (value < 0) return 'negative';
  return '';
}

function formatNumber(value: number | null | undefined): string {
  if (value == null) return '--';
  return value.toLocaleString('en-US', { maximumFractionDigits: 6 });
}

function formatSignedMoney(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatSignedPercent(value: number): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

function formatTime(value?: string | null): string {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

async function loadData(options: { silent?: boolean } = {}) {
  if (!options.silent) loading.value = true;
  try {
    summary.value = await dashboardApi.getSummary(abortController.signal);
    lastUpdated.value = new Date();
    loadError.value = '';
  } catch (e) {
    if (options.silent) return;
    loadError.value = e instanceof Error ? e.message : '加载失败，请稍后重试。';
    console.error('加载概览失败:', e);
    summary.value = null;
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  await loadData();
  pollTimer = setInterval(() => loadData({ silent: true }), 5000);
  tickTimer = setInterval(() => {
    nowTick.value = Date.now();
  }, 1000);
});

onUnmounted(() => {
  abortController.abort();
  if (pollTimer) clearInterval(pollTimer);
  if (tickTimer) clearInterval(tickTimer);
});
</script>

<style scoped>
.header-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.run-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  height: 30px;
  padding: 0 12px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid transparent;
}

.run-pill.is-running {
  background: var(--color-success-subtle);
  color: var(--color-success);
  border-color: rgba(63, 185, 80, 0.25);
}

.run-pill.is-stopped {
  background: var(--bg-tertiary);
  color: var(--text-muted);
  border-color: var(--border-color);
}

.run-pill-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
  flex-shrink: 0;
}

.refresh-note {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.account-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
  padding: 14px 18px;
  margin-bottom: 16px;
  background: var(--bg-card);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-lg);
}

.strip-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.strip-label {
  font-size: 11px;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.strip-value {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.strip-value.mono {
  font-family: var(--font-mono);
}

.order-id-cell {
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.holding-cell {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--color-accent);
  font-weight: 600;
  white-space: nowrap;
}

.time-cell {
  font-variant-numeric: tabular-nums;
}
</style>

<template>
  <div class="page-container live-page">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="activity" :size="21" />
        </span>
        <div>
          <h1 class="page-title">实时交易</h1>
          <p class="page-subtitle">管理沙盒自动交易的配置与运行状态</p>
        </div>
      </div>
      <div class="header-meta">
        <span class="run-pill" :class="running ? 'is-running' : 'is-stopped'">
          <span class="run-pill-dot"></span>
          {{ running ? '运行中' : '已停止' }}
        </span>
        <span v-if="lastUpdatedText" class="refresh-note">
          <Icons name="clock" :size="13" />
          更新于 {{ lastUpdatedText }}
        </span>
      </div>
    </header>

    <div class="safety-note">
      <Icons name="alert-triangle" :size="15" />
      <span>仅允许使用沙盒/模拟盘配置启动自动交易；实盘配置会被拒绝。启动后会按 K 线周期自动执行策略信号。</span>
    </div>

    <div class="command-deck">
      <section class="panel config-panel">
        <div class="panel-head">
          <h2 class="panel-title">
            <Icons name="sliders" :size="17" />
            自动交易配置
          </h2>
        </div>

        <div class="field-grid">
          <div class="form-group field-all">
            <label for="live-config">交易所配置（仅沙盒）</label>
            <select id="live-config" v-model="form.config_id" :disabled="running || loading">
              <option value="">请选择</option>
              <option v-for="cfg in sandboxConfigs" :key="cfg.id" :value="cfg.id">
                {{ cfg.name }} · {{ cfg.exchange_id }} · {{ cfg.market_type }}
              </option>
            </select>
          </div>
          <div class="form-group">
            <label for="live-strategy">策略</label>
            <select
              id="live-strategy"
              v-model="form.strategy"
              :disabled="running || loading"
              @change="applyStrategyDefaults"
            >
              <option v-for="s in strategies" :key="s.id" :value="s.id">
                {{ s.name }} ({{ s.id }})
              </option>
            </select>
          </div>
          <div class="form-group">
            <label for="live-symbol">交易对</label>
            <input
              id="live-symbol"
              v-model="form.symbol"
              :disabled="running || loading"
              placeholder="BTC/USDT"
            />
          </div>
          <div class="form-group">
            <label for="live-timeframe">K 线周期</label>
            <select id="live-timeframe" v-model="form.timeframe" :disabled="running || loading">
              <option v-for="tf in timeframes" :key="tf" :value="tf">{{ tf }}</option>
            </select>
          </div>
        </div>

        <p v-if="!sandboxConfigs.length" class="hint">
          <Icons name="info" :size="14" />
          暂无可用的沙盒配置，请先在「交易所配置」中添加沙盒/模拟盘配置。
        </p>
        <p v-else-if="selectedConfig" class="hint">
          <Icons name="info" :size="14" />
          使用交易所配置：{{ selectedConfig.market_type === 'swap' ? `${selectedConfig.leverage ?? 1}x ${selectedConfig.margin_mode === 'isolated' ? '逐仓' : '全仓'} · ${selectedConfig.position_mode === 'hedge' ? '双向持仓' : '单向持仓'}` : '现货（无杠杆）' }}
          · 默认{{ selectedConfig.default_order_type === 'limit' ? '限价单' : '市价单' }}
        </p>

        <div v-if="Object.keys(currentStrategyParams).length" class="params-block">
          <div class="params-head">
            <span class="params-title">
              <Icons name="settings" :size="14" />
              策略参数
            </span>
            <span class="params-strategy">{{ currentStrategy?.name || form.strategy }}</span>
          </div>
          <div class="params-grid">
            <div v-for="(_, key) in currentStrategyParams" :key="key" class="form-group param-group">
              <label :for="`live-param-${key}`">{{ paramLabel(String(key)) }}</label>
              <input
                :id="`live-param-${key}`"
                v-model.number="form.params[key]"
                type="number"
                step="any"
                :disabled="running || loading"
              />
            </div>
          </div>
        </div>

        <div class="config-footer">
          <label class="switch-row" :class="{ 'is-disabled': running || loading }">
            <input
              v-model="form.dry_run"
              type="checkbox"
              class="switch-input"
              :disabled="running || loading"
            />
            <span class="switch-track" aria-hidden="true">
              <span class="switch-thumb"></span>
            </span>
            <span class="switch-text">
              <span class="switch-label">仅本地模拟成交</span>
              <span class="switch-desc">不向模拟盘发单，仅本地记录成交</span>
            </span>
          </label>

          <div class="button-row config-actions">
            <button
              class="btn btn-primary"
              @click="startTrading"
              :disabled="running || loading || !form.config_id"
            >
              <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
              <Icons v-else name="zap" :size="16" />
              {{ loading ? '处理中...' : '启动自动交易' }}
            </button>
            <button class="btn btn-stop" @click="stopTrading" :disabled="!running || loading">
              <Icons name="x" :size="16" />
              停止自动交易
            </button>
          </div>
        </div>
      </section>

      <aside class="panel status-panel">
        <div class="panel-head">
          <h2 class="panel-title">
            <Icons name="bar-chart" :size="17" />
            运行状态
          </h2>
          <button
            class="icon-btn"
            type="button"
            @click="refreshStatus()"
            :disabled="loading"
            title="刷新状态"
            aria-label="刷新状态"
          >
            <Icons name="refresh-cw" :size="15" :class="{ spin: loading }" />
          </button>
        </div>

        <div class="state-banner" :class="running ? 'state-running' : 'state-stopped'">
          <span class="state-indicator"><span class="state-dot"></span></span>
          <div class="state-copy">
            <div class="state-title">{{ running ? '自动交易运行中' : '等待启动' }}</div>
            <div class="state-desc">{{ stateDescription }}</div>
          </div>
        </div>

        <dl v-if="status" class="detail-list">
          <div class="detail-row">
            <dt>配置</dt>
            <dd>{{ status.config_name || status.config_id || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>交易所</dt>
            <dd>{{ status.exchange || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>交易对</dt>
            <dd class="mono">{{ status.symbol || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>周期</dt>
            <dd class="mono">{{ status.timeframe || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>策略</dt>
            <dd>{{ statusStrategyName || '-' }}</dd>
          </div>
          <div class="detail-row">
            <dt>成交模式</dt>
            <dd>{{ tradeModeLabel }}</dd>
          </div>
          <div v-if="status.leverage" class="detail-row">
            <dt>杠杆 / 保证金</dt>
            <dd class="mono">{{ status.leverage }}x · {{ status.margin_mode === 'isolated' ? '逐仓' : '全仓' }}</dd>
          </div>
          <div v-if="status.position_mode" class="detail-row">
            <dt>持仓模式</dt>
            <dd>{{ status.position_mode === 'hedge' ? '双向持仓' : '单向持仓' }}</dd>
          </div>
          <div v-if="status.default_order_type" class="detail-row">
            <dt>默认下单</dt>
            <dd>{{ status.default_order_type === 'limit' ? '限价单' : '市价单' }}</dd>
          </div>
          <div class="detail-row">
            <dt>启动时间</dt>
            <dd class="mono">{{ formatTime(status.started_at) }}</dd>
          </div>
          <div class="detail-row">
            <dt>挂单数</dt>
            <dd class="mono">{{ status.open_orders ?? 0 }}</dd>
          </div>
          <div v-if="status.last_price" class="detail-row">
            <dt>最新价</dt>
            <dd class="mono">${{ formatNumber(status.last_price) }}</dd>
          </div>
          <div v-if="status.last_signal" class="detail-row">
            <dt>最新信号</dt>
            <dd class="mono">{{ status.last_signal.toUpperCase() }}</dd>
          </div>
          <div v-if="status.last_tick_at" class="detail-row">
            <dt>最近检查</dt>
            <dd class="mono">{{ formatTime(status.last_tick_at) }}</dd>
          </div>
        </dl>
        <div v-else class="empty-inline">暂无运行数据</div>

        <div v-if="status?.error" class="alert alert-error status-error">
          <Icons name="alert-triangle" :size="16" />
          <span>{{ status.error }}</span>
        </div>
      </aside>
    </div>

    <template v-if="status">
      <div class="page-section">
        <div class="section-head">
          <h2 class="page-section-title">
            <Icons name="pie-chart" :size="17" />
            运行指标
          </h2>
        </div>
        <div class="metrics-row live-metrics">
          <MetricCard label="持仓方向" :value="positionLabel" :tone="positionTone" />
          <MetricCard
            :label="positionAsset ? `持仓数量 (${positionAsset})` : '持仓数量'"
            :value="Number(activePosition?.size || 0)"
          />
          <MetricCard
            label="持仓均价"
            :value="activePosition?.entry_price ?? null"
            type="currency"
          />
          <MetricCard
            label="当前权益"
            :value="summary?.account?.total_equity ?? status.account?.total_equity ?? null"
            type="currency"
          />
          <MetricCard
            label="未实现盈亏"
            :value="summary?.account?.unrealized_pnl ?? activePosition?.unrealized_pnl ?? 0"
            type="currency"
            :tone="signTone(Number(summary?.account?.unrealized_pnl ?? activePosition?.unrealized_pnl ?? 0))"
          />
          <MetricCard
            label="当日盈亏"
            :value="summary?.account?.today_pnl ?? Number(status.risk?.daily_pnl || 0)"
            type="currency"
            :tone="signTone(Number(summary?.account?.today_pnl ?? status.risk?.daily_pnl ?? 0))"
          />
          <MetricCard
            label="手续费"
            :value="summary?.metrics?.fees ?? 0"
            type="currency"
            hint="已成交累计手续费"
          />
          <MetricCard label="成交笔数" :value="totalTrades" />
        </div>
      </div>

      <div class="page-section trades-section">
        <div class="section-head">
          <h2 class="page-section-title">
            <Icons name="list" :size="17" />
            历史下单记录
            <span v-if="totalTrades" class="badge badge-neutral">
              {{ totalTrades }} 笔
            </span>
          </h2>
          <span class="auto-note">
            <span class="auto-dot"></span>
            持久化保存 · 每 3 秒自动刷新
          </span>
        </div>

        <div v-if="trades.length > 0" class="table-wrapper">
          <table class="data-table trades-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>交易所</th>
                <th>方向</th>
                <th>开平</th>
                <th>交易对</th>
                <th class="num">成交价</th>
                <th class="num">数量</th>
                <th class="num">手续费</th>
                <th class="num">盈亏</th>
                <th>持仓时间</th>
                <th>模式</th>
                <th>状态</th>
                <th>原因</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="t in trades" :key="t.id">
                <td class="time-cell">{{ formatTime(t.time) }}</td>
                <td class="exchange-cell">{{ t.exchange || '-' }}</td>
                <td>
                  <span class="side-badge" :class="t.side">{{ t.side.toUpperCase() }}</span>
                </td>
                <td>
                  <span
                    class="badge"
                    :class="t.action === 'close' ? 'badge-close' : t.action === 'open' ? 'badge-open' : 'badge-neutral'"
                    :title="actionTitle(t)"
                  >
                    {{ actionLabel(t) }}
                  </span>
                </td>
                <td class="font-mono">{{ t.symbol }}</td>
                <td class="font-mono num">${{ formatNumber(t.price) }}</td>
                <td class="font-mono num">
                  <span>{{ formatTradeAmount(t) }}</span>
                  <span v-if="t.contracts != null" class="trade-contracts">
                    {{ formatNumber(t.contracts) }} 张
                  </span>
                </td>
                <td class="font-mono num">{{ t.fee != null ? '$' + formatNumber(t.fee) : '--' }}</td>
                <td class="font-mono num" :class="pnlToneClass(t)">
                  {{ formatTradePnl(t) }}
                </td>
                <td
                  class="holding-cell"
                  :class="{ 'is-current': currentPositionOrder?.id === t.id }"
                  :title="tradeHoldingTitle(t)"
                >
                  {{ tradeHoldingDuration(t) }}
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
        <div v-else class="trades-empty">
          <span class="trades-empty-icon">
            <Icons name="activity" :size="22" />
          </span>
          <span class="trades-empty-title">暂无下单记录</span>
          <span class="trades-empty-desc">策略或持仓触发订单后会显示在这里，历史记录会持久化保存</span>
        </div>

        <div v-if="trades.length > 0 && historyTrades.length < historyTotal" class="history-more">
          <span class="history-more-text">
            已显示 {{ trades.length }} / 共 {{ historyTotal }} 笔
          </span>
          <button class="btn btn-secondary btn-sm" @click="loadMoreHistory" :disabled="historyLoading">
            <Icons v-if="historyLoading" name="refresh-cw" :size="14" class="spin" />
            <Icons v-else name="chevron-down" :size="14" />
            {{ historyLoading ? '加载中...' : '加载更多' }}
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import Icons from '@components/Icons.vue';
import { dashboardApi, exchangeApi, tradingApi } from '@shared/api';
import type {
  DashboardSummary,
  ExchangeConfig,
  TradingHistoryData,
  TradingStatusData,
  TradingStrategyInfo,
  TradingTrade,
} from '@shared/types';
import { useToast } from '@composables/useToast';
import {
  tradeModeLabel as tradeRecordModeLabel,
  tradeStatusClass,
  tradeStatusLabel,
} from '@shared/tradeDisplay';
import { formatHoldingDuration } from '@shared/duration';

const { success, error: showError } = useToast();

const PARAM_LABELS: Record<string, string> = {
  fast_period: '快速均线周期',
  slow_period: '慢速均线周期',
  period: '周期',
  oversold: '超卖阈值',
  overbought: '超买阈值',
  grid_num: '网格数量',
  grid_range_pct: '价格区间 (%)',
  stop_loss_pct: '止损比例 (%)',
  take_profit_pct: '止盈比例 (%)',
  signal_period: 'MACD 信号周期',
};

const HISTORY_PAGE_SIZE = 50;
const FORM_STORAGE_KEY = 'cryptoquant-live-form';

interface SavedLiveForm {
  config_id: string;
  strategy: string;
  symbol: string;
  timeframe: string;
  dry_run: boolean;
  params: Record<string, number>;
}

function readSavedForm(): SavedLiveForm | null {
  try {
    const raw = localStorage.getItem(FORM_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<SavedLiveForm>;
    if (!parsed || typeof parsed !== 'object') return null;
    return {
      config_id: typeof parsed.config_id === 'string' ? parsed.config_id : '',
      strategy: typeof parsed.strategy === 'string' ? parsed.strategy : 'ma_cross',
      symbol: typeof parsed.symbol === 'string' ? parsed.symbol : 'BTC/USDT',
      timeframe: typeof parsed.timeframe === 'string' ? parsed.timeframe : '5m',
      dry_run: typeof parsed.dry_run === 'boolean' ? parsed.dry_run : false,
      params: parsed.params && typeof parsed.params === 'object' ? parsed.params : {},
    };
  } catch {
    return null;
  }
}

function saveForm() {
  try {
    localStorage.setItem(FORM_STORAGE_KEY, JSON.stringify(form.value));
  } catch {
    /* localStorage may be unavailable */
  }
}

const configs = ref<ExchangeConfig[]>([]);
const strategies = ref<TradingStrategyInfo[]>([]);
const status = ref<TradingStatusData | null>(null);
const summary = ref<DashboardSummary | null>(null);
const historyTrades = ref<TradingTrade[]>([]);
const historyTotal = ref(0);
const historyLoading = ref(false);
const loading = ref(false);
const lastUpdated = ref<Date | null>(null);
const timeframes = ['1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1d', '1w'];
const form = ref({
  config_id: '',
  strategy: 'ma_cross',
  symbol: 'BTC/USDT',
  timeframe: '5m',
  dry_run: false,
  params: {} as Record<string, number>,
});

const sandboxConfigs = computed(() => configs.value.filter(c => c.sandbox === true));
const selectedConfig = computed(() => configs.value.find(c => c.id === form.value.config_id) ?? null);
const running = computed(() => Boolean(status.value?.running));
const currentStrategy = computed(() => strategies.value.find(s => s.id === form.value.strategy));
const currentStrategyParams = computed(() => currentStrategy.value?.params ?? {});

// Prefer the live OKX account position when the engine is stopped; the
// engine's in-memory position only exists while it is running.
const activePosition = computed(() => {
  const enginePos = status.value?.position;
  if (running.value && enginePos?.side && Number(enginePos.size || 0) > 0) {
    return enginePos;
  }
  const accountPositions = summary.value?.positions ?? [];
  if (!accountPositions.length) return enginePos;
  const symbol = status.value?.symbol || form.value.symbol;
  const match = accountPositions.find(p => p.symbol === symbol || p.symbol.startsWith(symbol));
  const chosen = match ?? accountPositions[0];
  return {
    side: chosen.side,
    size: chosen.size,
    entry_price: chosen.entry_price,
    mark_price: chosen.mark_price,
    unrealized_pnl: chosen.unrealized_pnl,
    unrealized_pnl_pct: chosen.unrealized_pnl_pct,
    position_value: chosen.position_value,
    leverage: chosen.leverage,
    order_id: chosen.order_id,
    opened_at: chosen.opened_at,
  };
});

const activeSymbol = computed(
  () => status.value?.symbol || (summary.value?.positions ?? [])[0]?.symbol || form.value.symbol,
);
const positionAsset = computed(() => baseAsset(activeSymbol.value));

const positionLabel = computed(() => {
  const side = activePosition.value?.side;
  if (side === 'long') return '多';
  if (side === 'short') return '空';
  return '空仓';
});

const positionTone = computed<'positive' | 'negative' | 'default'>(() => {
  const side = activePosition.value?.side;
  if (side === 'long') return 'positive';
  if (side === 'short') return 'negative';
  return 'default';
});

// Ticks every second so the holding duration stays live between polls.
const nowTick = ref(Date.now());
let tickTimer: ReturnType<typeof setInterval> | null = null;

const currentPositionOrder = computed<TradingTrade | null>(() => {
  const pos = activePosition.value;
  if (!pos || !pos.side || Number(pos.size || 0) <= 0) return null;
  const posSymbol = activeSymbol.value;
  const openedMs = pos.opened_at ? new Date(pos.opened_at).getTime() : NaN;
  return (
    trades.value.find(t => {
      const sameSymbol =
        !posSymbol ||
        t.symbol === posSymbol ||
        t.symbol.startsWith(posSymbol) ||
        posSymbol.startsWith(t.symbol);
      if (!sameSymbol || t.action !== 'open') return false;
      if (pos.order_id && t.order_id && t.order_id === pos.order_id) return true;
      return !Number.isNaN(openedMs) && Math.abs(new Date(t.time).getTime() - openedMs) < 1000;
    }) ?? null
  );
});

function tradeHoldingDuration(trade: TradingTrade): string {
  if (currentPositionOrder.value?.id !== trade.id) return '--';
  return formatHoldingDuration(activePosition.value?.opened_at || trade.time, nowTick.value) ?? '--';
}

function tradeHoldingTitle(trade: TradingTrade): string {
  if (currentPositionOrder.value?.id !== trade.id) return '';
  return `当前持仓自 ${formatTime(activePosition.value?.opened_at || trade.time)} 开出`;
}

const statusStrategyName = computed(() => {
  const s = status.value;
  if (!s) return '';
  if (s.strategy?.name) return s.strategy.name;
  if (s.strategy_id) {
    const found = strategies.value.find(item => item.id === s.strategy_id);
    return found ? found.name : s.strategy_id;
  }
  return '';
});

const tradeModeLabel = computed(() => {
  const s = status.value;
  if (!s) return '-';
  if (s.dry_run === null || s.dry_run === undefined) return '-';
  if (s.dry_run) return '本地模拟成交';
  return s.sandbox === false ? '实盘真实下单' : '模拟盘真实下单';
});

const stateDescription = computed(() => {
  const s = status.value;
  if (!s) return '选择沙盒配置并启动自动交易';
  if (running.value) {
    const parts = [statusStrategyName.value, s.symbol, s.timeframe].filter(Boolean);
    return parts.length ? parts.join(' · ') : '策略正在按 K 线周期执行';
  }
  return '策略当前未运行，可在左侧调整配置后启动';
});

const lastUpdatedText = computed(() => {
  if (!lastUpdated.value) return '';
  return lastUpdated.value.toLocaleTimeString('zh-CN', { hour12: false });
});

const trades = computed<TradingTrade[]>(() => {
  const accountTrades = summary.value?.trades ?? [];
  if (accountTrades.length) return accountTrades;
  return historyTrades.value;
});

const totalTrades = computed(() =>
  Math.max(
    Number(summary.value?.metrics?.total_trades || 0),
    historyTotal.value,
    trades.value.length,
    Number(status.value?.trade_history_count || 0),
  ),
);

let pollTimer: ReturnType<typeof setInterval> | null = null;
const abortController = new AbortController();

onUnmounted(() => {
  abortController.abort();
  if (pollTimer) clearInterval(pollTimer);
});

function paramLabel(key: string): string {
  return PARAM_LABELS[key] || key.replace(/_/g, ' ');
}

function signTone(value: number): 'positive' | 'negative' | 'default' {
  if (value > 0) return 'positive';
  if (value < 0) return 'negative';
  return 'default';
}

function formatNumber(num: number | null | undefined): string {
  if (num == null) return '--';
  return num.toLocaleString('en-US', { maximumFractionDigits: 8 });
}

function baseAsset(symbol: string): string {
  return symbol.split('/')[0]?.split(':')[0] || '';
}

function formatTradeAmount(trade: TradingTrade): string {
  const unit = baseAsset(trade.symbol);
  return unit ? `${formatNumber(trade.amount)} ${unit}` : formatNumber(trade.amount);
}

function actionLabel(trade: TradingTrade): string {
  if (trade.action === 'close') return '平仓';
  if (trade.action === 'open') return '开仓';
  return '-';
}

function actionTitle(trade: TradingTrade): string {
  if (trade.action === 'close') return '减仓成交（含已实现盈亏）';
  if (trade.action === 'open') return '加仓成交';
  return '未知（历史数据无开平标记）';
}

function pnlToneClass(trade: TradingTrade): string {
  if (trade.pnl == null || trade.pnl === 0) return '';
  return trade.pnl > 0 ? 'positive' : 'negative';
}

function formatTradePnl(trade: TradingTrade): string {
  if (trade.pnl == null) return '--';
  if (trade.pnl === 0) return '-';
  const sign = trade.pnl > 0 ? '+' : '';
  const pct = trade.pnl_pct != null ? ` (${sign}${formatNumber(trade.pnl_pct)}%)` : '';
  return `${sign}${formatNumber(trade.pnl)}${pct}`;
}

function formatTime(value?: string | null): string {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function applyHistoryPage(data: TradingHistoryData | null, mode: 'reset' | 'merge' | 'append') {
  if (!data) return;
  const incoming = data.trades ?? [];
  if (mode === 'reset') {
    historyTrades.value = incoming;
  } else if (mode === 'merge') {
    const seen = new Set(incoming.map(t => t.id));
    const older = historyTrades.value.filter(t => !seen.has(t.id));
    const merged = [...incoming, ...older];
    merged.sort((a, b) => new Date(b.time).getTime() - new Date(a.time).getTime());
    historyTrades.value = merged;
  } else {
    const seen = new Set(historyTrades.value.map(t => t.id));
    historyTrades.value = [...historyTrades.value, ...incoming.filter(t => !seen.has(t.id))];
  }
  historyTotal.value = Number(data.total ?? 0);
}

async function loadMoreHistory() {
  if (historyLoading.value || historyTrades.value.length >= historyTotal.value) return;
  historyLoading.value = true;
  try {
    const data = await tradingApi.getHistory({
      limit: HISTORY_PAGE_SIZE,
      offset: historyTrades.value.length,
    }, abortController.signal);
    applyHistoryPage(data, 'append');
  } catch (e: unknown) {
    const err = e as { error?: string; message?: string };
    showError('加载历史记录失败: ' + (err.error || err.message || '未知错误'));
  } finally {
    historyLoading.value = false;
  }
}

function applyStrategyDefaults() {
  form.value.params = { ...(currentStrategy.value?.params ?? {}) };
}

async function loadInitial() {
  loading.value = true;
  try {
    const [cfgList, strategyList, current, history, accountSummary] = await Promise.all([
      exchangeApi.listExchanges(abortController.signal),
      tradingApi.getStrategies(abortController.signal),
      tradingApi.getStatus(abortController.signal),
      tradingApi.getHistory({ limit: HISTORY_PAGE_SIZE, offset: 0 }, abortController.signal).catch(() => null),
      dashboardApi.getSummary(abortController.signal).catch(() => null),
    ]);
    configs.value = cfgList || [];
    strategies.value = strategyList || [];
    status.value = current;
    summary.value = accountSummary;
    applyHistoryPage(history, 'reset');
    lastUpdated.value = new Date();

    const saved = readSavedForm();
    if (saved) {
      if (strategies.value.some(s => s.id === saved.strategy)) form.value.strategy = saved.strategy;
      if (saved.symbol) form.value.symbol = saved.symbol;
      if (timeframes.includes(saved.timeframe)) form.value.timeframe = saved.timeframe;
      if (typeof saved.dry_run === 'boolean') form.value.dry_run = saved.dry_run;
      if (saved.config_id && sandboxConfigs.value.some(c => c.id === saved.config_id)) {
        form.value.config_id = saved.config_id;
      }
      form.value.params = { ...saved.params };
    }

    if (strategies.value.length && !strategies.value.some(s => s.id === form.value.strategy)) {
      form.value.strategy = strategies.value[0].id;
    }
    if (!saved) applyStrategyDefaults();

    if (current?.running) {
      if (current.config_id) form.value.config_id = current.config_id;
      if (current.strategy_id) form.value.strategy = current.strategy_id;
      if (current.symbol) form.value.symbol = current.symbol;
      if (current.timeframe) form.value.timeframe = current.timeframe;
      if (current.dry_run !== null && current.dry_run !== undefined) form.value.dry_run = current.dry_run;
    } else if (!form.value.config_id && sandboxConfigs.value.length) {
      form.value.config_id = sandboxConfigs.value[0].id;
    }
  } catch (e: unknown) {
    const err = e as { error?: string; message?: string };
    showError('加载失败: ' + (err.error || err.message || '未知错误'));
  } finally {
    loading.value = false;
  }
}

async function refreshStatus(options: { silent?: boolean } = {}) {
  try {
    const [nextStatus, history, accountSummary] = await Promise.all([
      tradingApi.getStatus(abortController.signal),
      tradingApi.getHistory({ limit: HISTORY_PAGE_SIZE, offset: 0 }, abortController.signal).catch(() => null),
      dashboardApi.getSummary(abortController.signal).catch(() => null),
    ]);
    status.value = nextStatus;
    if (accountSummary) summary.value = accountSummary;
    applyHistoryPage(history, historyTrades.value.length ? 'merge' : 'reset');
    lastUpdated.value = new Date();
  } catch (e: unknown) {
    if (options.silent) return;
    const err = e as { error?: string; message?: string };
    showError('刷新状态失败: ' + (err.error || err.message || '未知错误'));
  }
}

async function startTrading() {
  if (!form.value.config_id) return showError('请选择沙盒交易所配置');
  if (!form.value.symbol.trim()) return showError('请填写交易对');
  const params: Record<string, number> = {};
  for (const key of Object.keys(currentStrategyParams.value)) {
    const value = Number(form.value.params[key]);
    if (!Number.isFinite(value)) return showError(`参数 ${key} 必须是数字`);
    params[key] = value;
  }
  if (!form.value.dry_run) {
    const label = form.value.symbol.trim();
    const confirmed = window.confirm(
      `即将向模拟盘真实下单：${form.value.strategy} · ${label} · ${form.value.timeframe}。是否继续？`
    );
    if (!confirmed) return;
  }
  saveForm();
  loading.value = true;
  try {
    status.value = await tradingApi.start({
      config_id: form.value.config_id,
      strategy: form.value.strategy,
      symbol: form.value.symbol.trim(),
      timeframe: form.value.timeframe,
      dry_run: form.value.dry_run,
      params,
    }, abortController.signal);
    lastUpdated.value = new Date();
    success(form.value.dry_run ? '自动交易已启动（本地模拟成交）' : '自动交易已启动（模拟盘下单）');
  } catch (e: unknown) {
    const err = e as { error?: string; message?: string };
    showError('启动失败: ' + (err.error || err.message || '未知错误'));
  } finally {
    loading.value = false;
  }
}

async function stopTrading() {
  loading.value = true;
  try {
    status.value = await tradingApi.stop(abortController.signal);
    lastUpdated.value = new Date();
    success('自动交易已停止');
  } catch (e: unknown) {
    const err = e as { error?: string; message?: string };
    showError('停止失败: ' + (err.error || err.message || '未知错误'));
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  await loadInitial();
  pollTimer = setInterval(() => refreshStatus({ silent: true }), 3000);
  tickTimer = setInterval(() => {
    nowTick.value = Date.now();
  }, 1000);
});

onUnmounted(() => {
  if (tickTimer) clearInterval(tickTimer);
});
</script>

<style scoped>
/* ---------- 顶部状态栏 ---------- */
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
  letter-spacing: 0.02em;
  border: 1px solid transparent;
  transition: background-color 0.3s ease, color 0.3s ease, border-color 0.3s ease;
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
  position: relative;
  flex-shrink: 0;
}

.run-pill.is-running .run-pill-dot::after {
  content: '';
  position: absolute;
  inset: -4px;
  border-radius: 50%;
  border: 1px solid currentColor;
  opacity: 0.5;
  animation: ping 1.8s cubic-bezier(0, 0, 0.2, 1) infinite;
}

.refresh-note {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

/* ---------- 安全提示 ---------- */
.safety-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 14px;
  margin-bottom: 16px;
  background: var(--color-warning-subtle);
  border: 1px solid rgba(210, 153, 34, 0.22);
  border-radius: var(--radius-md);
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.safety-note > svg {
  color: var(--color-warning);
  flex-shrink: 0;
  margin-top: 1px;
}

/* ---------- 主控制台布局 ---------- */
.command-deck {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(300px, 1fr);
  gap: 16px;
  align-items: start;
  margin-bottom: 26px;
}

.panel {
  background: var(--bg-card);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-lg);
  padding: 18px 20px;
  min-width: 0;
  transition: border-color var(--transition-normal) var(--ease-out),
    background-color 0.3s ease;
}

.panel:hover {
  border-color: var(--border-color-light);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.panel-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-secondary);
  letter-spacing: 0.01em;
}

.panel-title > svg {
  color: var(--color-accent);
  flex-shrink: 0;
}

.icon-btn {
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  color: var(--text-muted);
  cursor: pointer;
  transition: color var(--transition-fast) var(--ease-default),
    border-color var(--transition-fast) var(--ease-default),
    background-color var(--transition-fast) var(--ease-default);
}

.icon-btn:hover:not(:disabled) {
  color: var(--color-accent);
  border-color: var(--color-accent);
  background: var(--color-accent-subtle);
}

.icon-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* ---------- 配置表单 ---------- */
.field-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) minmax(0, 0.75fr);
  gap: 14px;
}

.field-all {
  grid-column: 1 / -1;
}

.params-block {
  margin-top: 16px;
  padding: 14px 16px;
  background: var(--bg-surface);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-md);
}

.params-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.params-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--text-muted);
}

.params-strategy {
  max-width: 55%;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--color-accent-subtle);
  color: var(--color-accent);
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.params-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 12px 14px;
}

.param-group input {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.config-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-top: 18px;
  padding-top: 16px;
  border-top: 1px solid var(--border-color-subtle);
}

.config-actions {
  margin-top: 0;
}

.switch-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex: 1 1 230px;
  min-width: 0;
  cursor: pointer;
  user-select: none;
}

.switch-row.is-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.switch-input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}

.switch-track {
  position: relative;
  width: 36px;
  height: 20px;
  flex-shrink: 0;
  border-radius: 999px;
  background: var(--bg-tertiary);
  border: 1px solid var(--border-color);
  transition: background-color var(--transition-fast) var(--ease-default),
    border-color var(--transition-fast) var(--ease-default);
}

.switch-thumb {
  position: absolute;
  top: 2px;
  left: 2px;
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background: var(--text-muted);
  transition: transform var(--transition-normal) var(--ease-out),
    background-color var(--transition-fast) var(--ease-default);
}

.switch-input:checked + .switch-track {
  background: var(--color-accent-subtle);
  border-color: var(--color-accent);
}

.switch-input:checked + .switch-track .switch-thumb {
  transform: translateX(16px);
  background: var(--color-accent);
}

.switch-input:focus-visible + .switch-track {
  outline: 2px solid var(--color-accent);
  outline-offset: 2px;
}

.switch-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.switch-label {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--text-primary);
}

.switch-desc {
  font-size: 11.5px;
  line-height: 1.35;
  color: var(--text-muted);
}

.btn-stop {
  background: var(--color-danger-subtle);
  color: var(--color-danger);
  border-color: rgba(248, 81, 73, 0.3);
}

.btn-stop:hover:not(:disabled) {
  background: var(--color-danger);
  border-color: transparent;
  color: #ffffff;
  box-shadow: var(--shadow-glow-danger);
}

/* ---------- 运行状态面板 ---------- */
.state-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 14px;
  margin-bottom: 14px;
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  transition: background-color 0.3s ease, border-color 0.3s ease;
}

.state-banner.state-running {
  background: var(--color-success-subtle);
  border-color: rgba(63, 185, 80, 0.25);
}

.state-indicator {
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--bg-tertiary);
}

.state-running .state-indicator {
  background: var(--color-success-subtle);
}

.state-dot {
  position: relative;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: var(--text-muted);
}

.state-running .state-dot {
  background: var(--color-success);
}

.state-running .state-dot::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: var(--color-success);
  opacity: 0.55;
  animation: statusPulse 1.6s ease-out infinite;
}

.state-copy {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.state-title {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--text-primary);
}

.state-desc {
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}

.detail-list {
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
}

.detail-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 14px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--border-color-subtle);
}

.detail-row:last-child {
  border-bottom: none;
  padding-bottom: 2px;
}

.detail-row dt {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.detail-row dd {
  margin: 0;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-primary);
  text-align: right;
  overflow-wrap: anywhere;
}

.detail-row dd.mono {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
}

.status-error {
  margin: 14px 0 0;
}

/* ---------- 区块标题 ---------- */
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.section-head .page-section-title {
  margin-bottom: 0;
}

.auto-note {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.auto-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-success);
  opacity: 0.8;
  animation: blink 2s ease-in-out infinite;
}

/* ---------- 运行指标 ---------- */
.metrics-row.live-metrics {
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 0;
}

.metrics-row.live-metrics :deep(.metric-card) {
  min-height: 98px;
  padding: 15px 16px;
}

.metrics-row.live-metrics :deep(.metric-value) {
  font-size: 22px;
}

/* ---------- 最近成交 ---------- */
.trades-section {
  margin-bottom: 0;
}

.trades-table {
  min-width: 840px;
}

.trades-table td.time-cell {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--text-muted);
}

.trades-table td.holding-cell {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.trades-table td.holding-cell.is-current {
  color: var(--color-accent);
  font-weight: 600;
}

.trades-table td.exchange-cell {
  font-size: 12px;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.trades-table td:last-child {
  white-space: normal;
  min-width: 150px;
  max-width: 280px;
  overflow-wrap: anywhere;
}

.history-more {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding: 10px 14px;
  background: var(--bg-surface);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-md);
}

.history-more-text {
  font-size: 12px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.trade-contracts {
  display: block;
  font-size: 11px;
  color: var(--text-muted);
}

.side-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 42px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  font-family: var(--font-mono);
  line-height: 1.5;
}

.side-badge.buy {
  background: var(--color-success-subtle);
  color: var(--color-success);
  border: 1px solid rgba(63, 185, 80, 0.22);
}

.side-badge.sell {
  background: var(--color-danger-subtle);
  color: var(--color-danger);
  border: 1px solid rgba(248, 81, 73, 0.22);
}

.badge-open {
  background: var(--color-info-subtle);
  color: var(--color-info);
  border: 1px solid rgba(88, 166, 255, 0.22);
}

.badge-close {
  background: var(--color-warning-subtle);
  color: var(--color-warning);
  border: 1px solid rgba(210, 153, 34, 0.22);
}

.trades-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 40px 20px;
  text-align: center;
  background: var(--bg-card);
  border: 1px dashed var(--border-color);
  border-radius: var(--radius-lg);
}

.trades-empty-icon {
  width: 46px;
  height: 46px;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 5px;
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  border: 1px solid var(--border-color-subtle);
  color: var(--text-muted);
}

.trades-empty-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-secondary);
}

.trades-empty-desc {
  font-size: 12px;
  color: var(--text-muted);
}

/* ---------- 动画 ---------- */
@keyframes ping {
  75%,
  100% {
    transform: scale(1.8);
    opacity: 0;
  }
}

@keyframes statusPulse {
  0% {
    transform: scale(1);
    opacity: 0.55;
  }
  100% {
    transform: scale(2.6);
    opacity: 0;
  }
}

@keyframes blink {
  50% {
    opacity: 0.25;
  }
}

/* ---------- 响应式 ---------- */
@media (max-width: 1200px) {
  .metrics-row.live-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 1120px) {
  .command-deck {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 860px) {
  .field-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }

  .field-all {
    grid-column: auto;
  }

  .panel {
    padding: 14px;
  }

  .config-footer {
    align-items: stretch;
  }

  .config-actions {
    width: 100%;
  }

  .config-actions .btn {
    flex: 1;
  }

  .metrics-row.live-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  .metrics-row.live-metrics :deep(.metric-card) {
    padding: 14px 15px;
    min-height: 94px;
  }

  .metrics-row.live-metrics :deep(.metric-value) {
    font-size: 20px;
  }
}

@media (max-width: 360px) {
  .metrics-row.live-metrics {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

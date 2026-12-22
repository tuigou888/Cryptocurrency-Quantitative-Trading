<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="flask" :size="21" />
        </span>
        <div>
          <h1 class="page-title">虚拟盘交易</h1>
          <p class="page-subtitle">使用沙盒账户模拟下单与管理持仓</p>
        </div>
      </div>
    </header>

    <div class="alert alert-warning">
      <Icons name="alert-triangle" :size="16" />
      <span>当前为虚拟盘模式，不会产生真实交易</span>
    </div>

    <div class="controls">
      <div class="control-group config-group">
        <label for="sandbox-config">交易所配置</label>
        <select id="sandbox-config" v-model="configId" :disabled="loading">
          <option value="">请选择</option>
          <option v-for="cfg in configs" :key="cfg.id" :value="cfg.id">
            {{ cfg.name }} · {{ cfg.exchange_id }} · {{ cfg.market_type }}
          </option>
        </select>
      </div>
      <button class="btn btn-primary" @click="loadAll" :disabled="!configId || loading">
        <Icons v-if="loading" name="refresh-cw" :size="16" class="spin" />
        <Icons v-else name="refresh-cw" :size="16" />
        {{ loading ? '加载中...' : '加载账户' }}
      </button>
    </div>

    <div v-if="loading" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载账户数据中...</p>
    </div>

    <template v-else-if="ready">
      <div v-if="balances.length > 0" class="metrics-row">
        <MetricCard
          v-for="(b, i) in balances"
          :key="i"
          :label="`${b.currency} 可用余额`"
          :value="b.free ?? null"
          type="number"
          :decimals="4"
        />
      </div>

      <div class="page-section">
        <h2 class="page-section-title">
          <Icons name="sliders" :size="17" />
          下单
        </h2>
        <div class="panel">
          <div class="form-grid panel-form">
            <div class="form-group">
              <label for="order-symbol">交易对</label>
              <select id="order-symbol" v-model="orderForm.symbol">
                <option value="BTC/USDT">BTC/USDT</option>
                <option value="ETH/USDT">ETH/USDT</option>
              </select>
            </div>
            <div class="form-group">
              <label for="order-side">方向</label>
              <select id="order-side" v-model="orderForm.side">
                <option value="buy">买入</option>
                <option value="sell">卖出</option>
              </select>
            </div>
            <div class="form-group">
              <label for="order-price">价格</label>
              <input id="order-price" type="number" v-model="orderForm.price" placeholder="留空为市价" />
            </div>
            <div class="form-group">
              <label for="order-amount">{{ symbol.includes(':') ? '数量（张）' : '数量' }}</label>
              <input id="order-amount" type="number" v-model="orderForm.amount" placeholder="0.001" />
            </div>
          </div>

          <div class="button-row">
            <button class="btn btn-primary" @click="placeOrder" :disabled="loading">
              <Icons name="trending-up" :size="16" />
              下单
            </button>
            <button class="btn btn-danger" @click="cancelAll" :disabled="loading">
              <Icons name="x" :size="16" />
              撤销当前交易对挂单
            </button>
          </div>
        </div>
      </div>

      <div class="page-section">
        <h2 class="page-section-title">
          <Icons name="list" :size="17" />
          挂单列表
          <span v-if="orders.length" class="badge badge-neutral">{{ orders.length }} 笔</span>
        </h2>
        <div v-if="orders.length > 0" class="table-wrapper">
          <table class="data-table sandbox-table">
            <thead>
              <tr>
                <th>时间</th>
                <th>交易对</th>
                <th>方向</th>
                <th class="num">价格</th>
                <th class="num">数量</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(o, i) in orders" :key="i">
                <td class="time-cell">{{ formatTime(o.timestamp) }}</td>
                <td class="font-mono">{{ o.symbol }}</td>
                <td>
                  <span class="side-badge" :class="o.side">{{ o.side.toUpperCase() }}</span>
                </td>
                <td class="font-mono num">${{ formatNumber(o.price) }}</td>
                <td class="font-mono num">{{ o.amount }}</td>
                <td><span class="badge badge-sandbox">{{ o.status }}</span></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty-inline">暂无挂单</div>
      </div>

      <div class="page-section">
        <h2 class="page-section-title">
          <Icons name="pie-chart" :size="17" />
          持仓列表
          <span v-if="positions.length" class="badge badge-neutral">{{ positions.length }} 个</span>
        </h2>
        <div v-if="positions.length > 0" class="table-wrapper">
          <table class="data-table sandbox-table">
            <thead>
              <tr>
                <th>交易对</th>
                <th>方向</th>
                <th class="num">数量</th>
                <th class="num">入场价</th>
                <th class="num">当前价</th>
                <th class="num">未实现盈亏</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(p, i) in positions" :key="i">
                <td class="font-mono">{{ p.symbol }}</td>
                <td>
                  <span class="side-badge" :class="p.side === 'long' ? 'buy' : 'sell'">{{ p.side.toUpperCase() }}</span>
                </td>
                <td class="font-mono num">{{ p.size }}</td>
                <td class="font-mono num">${{ formatNumber(p.entry_price) }}</td>
                <td class="font-mono num">${{ formatNumber(p.mark_price) }}</td>
                <td class="font-mono num" :class="p.unrealized_pnl >= 0 ? 'positive' : 'negative'">
                  {{ formatPnl(p.unrealized_pnl) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-else class="empty-inline">暂无持仓</div>
      </div>
    </template>

    <div v-else class="empty-state">
      <Icons name="flask" :size="26" class="empty-state-icon" />
      <div class="empty-state-title">选择交易所配置</div>
      <div class="empty-state-desc">
        {{ message }} <router-link to="/exchanges">管理交易所配置</router-link>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue';
import MetricCard from '@components/MetricCard.vue';
import Icons from '@components/Icons.vue';
import { exchangeApi, sandboxApi } from '@shared/api';
import type { ExchangeConfig, SandboxBalance, SandboxOrder, SandboxPosition } from '@shared/types';
import { useToast } from '@composables/useToast';

const { success, error: showError } = useToast();

const configs = ref<ExchangeConfig[]>([]);
const ready = ref(false);
const message = ref('请选择沙箱配置');
const configId = ref('');
const balances = ref<SandboxBalance[]>([]);
const orders = ref<SandboxOrder[]>([]);
const positions = ref<SandboxPosition[]>([]);
const loading = ref(false);
const orderForm = ref({
  symbol: 'BTC/USDT',
  side: 'buy',
  price: '',
  amount: '',
});
const symbol = computed(() => {
  const config = configs.value.find(cfg => cfg.id === configId.value);
  return orderForm.value.symbol + (config?.market_type === 'swap' ? ':USDT' : '');
});
const abortController = new AbortController();

onUnmounted(() => {
  abortController.abort();
});

function formatNumber(num: number | null | undefined): string {
  return num != null ? num.toLocaleString('en-US') : '--';
}

function formatTime(value?: string | null): string {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatPnl(pnl: number | null | undefined): string {
  if (pnl == null) return '--';
  const sign = pnl >= 0 ? '+' : '-';
  return `${sign}$${Math.abs(pnl).toFixed(2)}`;
}

const { signal } = abortController;

function failure(e: unknown) {
  return (e as { error?: string }).error || '请检查服务连接';
}

async function loadAll() {
  ready.value = false;
  if (!configId.value) return;
  loading.value = true;
  try {
    const id = configId.value;
    const [bal, pos, ord] = await Promise.all([
      sandboxApi.getBalance(id, signal),
      sandboxApi.getPositions(id, signal),
      sandboxApi.getOrders(id, symbol.value, signal),
    ]);
    balances.value = bal.balances;
    positions.value = pos.positions;
    orders.value = ord.orders;
    ready.value = true;
  } catch (e) {
    message.value = '账户加载失败，请检查沙箱配置。' + failure(e);
  } finally {
    loading.value = false;
  }
}

async function placeOrder() {
  if (loading.value || !ready.value) return;
  const amount = Number(orderForm.value.amount);
  const price = orderForm.value.price === '' ? undefined : Number(orderForm.value.price);
  if (!Number.isFinite(amount) || amount <= 0) return showError('请输入有效数量');
  if (price !== undefined && (!Number.isFinite(price) || price <= 0)) return showError('请输入有效价格');
  loading.value = true;
  try {
    const order = await sandboxApi.placeOrder({
      config_id: configId.value, symbol: symbol.value, side: orderForm.value.side,
      type: price === undefined ? 'market' : 'limit', amount, price,
    }, signal);
    success('订单已提交 ' + order.order_id);
    await loadAll();
  } catch (e) {
    showError('请核对订单状态。' + failure(e));
  } finally {
    loading.value = false;
  }
}

async function cancelAll() {
  if (loading.value || !ready.value) return;
  loading.value = true;
  try {
    const result = await sandboxApi.cancelAllOrders(configId.value, symbol.value, signal);
    success('已撤销 ' + result.canceled + ' 笔挂单');
  } catch (e) {
    showError('撤单失败。' + failure(e));
  } finally {
    await loadAll();
  }
}

watch([configId, symbol], loadAll);

onMounted(async () => {
  try {
    const list = await exchangeApi.listExchanges(signal);
    configs.value = list.filter(cfg => cfg.sandbox === true);
    if (!configs.value.length) message.value = '暂无沙箱配置，请先使用测试密钥添加交易所。';
  } catch (e) {
    message.value = '加载配置失败。' + failure(e);
  }
});
</script>

<style scoped>
.config-group {
  flex: 1 1 280px;
  max-width: 460px;
}

.panel {
  background: var(--bg-card);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-lg);
  padding: 18px 20px;
}

.panel-form {
  padding: 0;
  border: none;
  background: transparent;
  border-radius: 0;
}

.sandbox-table {
  min-width: 640px;
}

.sandbox-table td.time-cell {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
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

@media (max-width: 860px) {
  .config-group {
    max-width: none;
  }

  .panel {
    padding: 14px;
  }
}
</style>

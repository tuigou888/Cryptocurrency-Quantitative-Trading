<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="settings" :size="21" />
        </span>
        <div>
          <h1 class="page-title">交易所配置</h1>
          <p class="page-subtitle">管理交易所 API 连接与沙盒环境</p>
        </div>
      </div>
      <div class="page-header-actions">
        <button class="btn btn-secondary" @click="loadExchanges">
          <Icons name="refresh-cw" :size="15" />
          刷新
        </button>
        <button class="btn btn-primary" @click="openAdd">
          <Icons name="plus" :size="15" />
          添加交易所
        </button>
      </div>
    </header>

    <div v-if="loading" class="loading">
      <div class="loading-spinner"></div>
      <p class="loading-text">加载交易所列表...</p>
    </div>

    <template v-else>
      <div v-if="exchanges.length > 0" class="exchange-grid">
        <div v-for="ex in exchanges" :key="ex.id" class="exchange-card">
          <div class="exchange-header">
            <div class="exchange-info">
              <div class="exchange-title-row">
                <span class="exchange-name">{{ ex.name }}</span>
                <span class="badge" :class="ex.sandbox ? 'badge-sandbox' : 'badge-live'">
                  {{ ex.sandbox ? '沙箱' : '实盘' }}
                </span>
              </div>
              <div class="exchange-meta">
                <span class="meta-chip">{{ ex.exchange_id }}</span>
                <span class="meta-chip">{{ ex.market_type === 'swap' ? '永续合约' : '现货' }}</span>
              </div>
              <div class="exchange-status" :class="ex.status">
                <span class="status-dot"></span>
                {{ ex.status === 'connected' ? '已连接' : '未连接' }}
              </div>
              <div v-if="ex.last_message && ex.status === 'connected'" class="exchange-message">
                {{ ex.last_message }}
              </div>
            </div>
            <div class="exchange-actions">
              <button class="btn btn-sm btn-secondary" @click="openEdit(ex)" title="编辑" aria-label="编辑">
                <Icons name="edit" :size="14" />
              </button>
              <button
                class="btn btn-sm btn-secondary"
                @click="testConn(ex.id)"
                :disabled="testingId === ex.id"
                :title="testingId === ex.id ? '测试中...' : '测试连接'"
                :aria-label="testingId === ex.id ? '测试中' : '测试连接'"
              >
                <Icons name="activity" :size="14" :class="{ spin: testingId === ex.id }" />
              </button>
              <button class="btn btn-sm btn-danger" @click="delEx(ex.id)" title="删除" aria-label="删除">
                <Icons name="trash" :size="14" />
              </button>
            </div>
          </div>
        </div>
      </div>

      <div v-else class="empty-state">
        <Icons name="settings" :size="26" class="empty-state-icon" />
        <div class="empty-state-title">暂无交易所配置</div>
        <div class="empty-state-desc">点击「添加交易所」按钮配置交易所 API</div>
        <button class="btn btn-primary" @click="openAdd">
          <Icons name="plus" :size="15" />
          添加交易所
        </button>
      </div>

      <div v-if="showModal" class="modal-overlay" @click="closeModal">
        <div class="modal-content" @click.stop role="dialog" aria-modal="true" aria-label="交易所配置">
          <div class="modal-header">
            <h3>{{ editingId ? '编辑交易所' : '添加交易所' }}</h3>
            <button class="btn btn-ghost btn-sm" @click="closeModal" aria-label="关闭">
              <Icons name="x" :size="16" />
            </button>
          </div>
          <div class="modal-body">
            <div class="form-grid">
              <div class="form-group">
                <label for="ex-name">名称</label>
                <input id="ex-name" v-model="form.name" placeholder="自定义名称" />
              </div>
              <div class="form-group">
                <label for="ex-exchange">交易所</label>
                <select id="ex-exchange" v-model="form.exchange_id" :disabled="Boolean(editingId)">
                  <option value="binance">Binance</option>
                  <option value="okx">OKX</option>
                  <option value="bybit">Bybit</option>
                </select>
              </div>
              <div class="form-group">
                <label for="ex-env">环境</label>
                <select id="ex-env" v-model="form.sandbox">
                  <option :value="true">沙箱（请使用测试密钥）</option>
                  <option :value="false">实盘</option>
                </select>
              </div>
              <div class="form-group">
                <label for="ex-market">市场</label>
                <select id="ex-market" v-model="form.market_type">
                  <option value="spot">现货</option>
                  <option value="swap">永续合约</option>
                </select>
              </div>
              <div v-if="form.exchange_id === 'okx'" class="form-group">
                <label for="ex-passphrase">Passphrase</label>
                <input id="ex-passphrase" v-model="form.password" type="password" :placeholder="editingId ? '留空保持不变' : ''" />
              </div>
              <div class="form-group">
                <label for="ex-api-key">API Key</label>
                <input id="ex-api-key" v-model="form.api_key" :placeholder="editingId ? '留空保持不变' : '输入API Key'" />
              </div>
              <div class="form-group">
                <label for="ex-secret">Secret</label>
                <input id="ex-secret" v-model="form.secret" type="password" :placeholder="editingId ? '留空保持不变' : '输入Secret'" />
              </div>
              <p v-if="form.sandbox && form.exchange_id === 'binance'" class="form-note">
                {{ form.market_type === 'swap' ? '请使用 Binance Demo Trading 密钥' : '请使用 Binance Spot Testnet 密钥' }}
              </p>
              <p v-if="editingId" class="form-note">仅填写需要修改的字段，留空的凭据将保持不变。</p>
            </div>
          </div>
          <div class="modal-footer">
            <button class="btn btn-secondary" @click="closeModal">
              <Icons name="x" :size="15" />
              取消
            </button>
            <button class="btn btn-primary" @click="saveExchange">
              <Icons name="check" :size="15" />
              保存
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue';
import Icons from '@components/Icons.vue';
import { exchangeApi } from '@shared/api';
import type { ExchangeConfig } from '@shared/types';
import { useToast } from '@composables/useToast';

const { success, error: showError } = useToast();

const exchanges = ref<ExchangeConfig[]>([]);
const loading = ref(true);
const editingId = ref<string | null>(null);
const showModal = ref(false);
const emptyForm = () => ({
  name: '', exchange_id: 'binance', api_key: '', secret: '', password: '',
  sandbox: true, market_type: 'spot',
});
const form = ref(emptyForm());
const abortController = new AbortController();

function openAdd() {
  editingId.value = null;
  form.value = emptyForm();
  showModal.value = true;
}

function openEdit(ex: ExchangeConfig) {
  editingId.value = ex.id;
  form.value = {
    name: ex.name,
    exchange_id: ex.exchange_id,
    api_key: '',
    secret: '',
    password: '',
    sandbox: ex.sandbox !== false,
    market_type: ex.market_type || 'spot',
  };
  showModal.value = true;
}

function closeModal() {
  showModal.value = false;
  editingId.value = null;
  form.value = emptyForm();
}

onUnmounted(() => {
  abortController.abort();
});

async function loadExchanges() {
  loading.value = true;
  try {
    exchanges.value = await exchangeApi.listExchanges(abortController.signal) || [];
  } catch (e) {
    showError((e as { error?: string }).error || '加载配置失败');
  } finally {
    loading.value = false;
  }
}

async function saveExchange() {
  try {
    const data = form.value;
    if (!data.name.trim()) return showError('请填写名称');
    if (!editingId.value) {
      if (!data.api_key || !data.secret || (data.exchange_id === 'okx' && !data.password)) {
        return showError('请填写名称和完整 API 凭据');
      }
      await exchangeApi.createExchange({
        ...data, id: Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-'),
        password: data.exchange_id === 'okx' ? data.password : '',
      }, abortController.signal);
      success('交易所添加成功');
    } else {
      const update = {
        ...data,
        id: editingId.value,
        password: data.exchange_id === 'okx' ? data.password : '',
      };
      await exchangeApi.updateExchange(editingId.value, update, abortController.signal);
      success('交易所已更新');
    }
    closeModal();
    await loadExchanges();
  } catch (e: unknown) {
    const err = e as Record<string, string>
    showError('失败: ' + (err.error || err.message || '未知错误'));
  }
}

async function delEx(id: string) {
  const target = exchanges.value.find(ex => ex.id === id);
  if (!window.confirm(`确定删除交易所配置「${target?.name || id}」吗？此操作不可撤销。`)) {
    return;
  }
  try {
    await exchangeApi.deleteExchange(id, abortController.signal);
    await loadExchanges();
    success('交易所已删除');
  } catch (e: unknown) {
    const err = e as Record<string, string>;
    showError('删除失败: ' + (err.error || err.message || '未知错误'));
  }
}

const testingId = ref<string | null>(null);

async function testConn(id: string) {
  if (testingId.value) return;
  testingId.value = id;
  try {
    const result = await exchangeApi.testConnection(id);
    const item = exchanges.value.find(ex => ex.id === id);
    if (item) {
      item.status = 'connected';
      item.last_message = (result as { message?: string }).message || '';
      item.last_tested_at = new Date().toISOString();
    }
    success((result as { message?: string }).message || '连接测试成功');
  } catch (e: unknown) {
    const item = exchanges.value.find(ex => ex.id === id);
    if (item) item.status = 'disconnected';
    const err = e as Record<string, string>
    showError('连接失败: ' + (err.error || err.message || '未知错误'));
  } finally {
    testingId.value = null;
  }
}

onMounted(() => { loadExchanges(); });
</script>

<style scoped>
.exchange-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 16px;
}

.exchange-card {
  background: var(--bg-card);
  border: 1px solid var(--border-color-subtle);
  border-radius: var(--radius-lg);
  padding: 18px 20px;
  transition: border-color var(--transition-normal) var(--ease-out),
    box-shadow var(--transition-normal) var(--ease-out),
    background-color 0.3s ease;
}

.exchange-card:hover {
  border-color: var(--border-color-light);
  box-shadow: var(--shadow-md);
  background: var(--bg-card-hover);
}

.exchange-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.exchange-info {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.exchange-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.exchange-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.exchange-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.meta-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  border: 1px solid var(--border-color-subtle);
  color: var(--text-muted);
  font-size: 11px;
  font-family: var(--font-mono);
  line-height: 1.5;
}

.exchange-status {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
  font-weight: 500;
}

.exchange-status.connected {
  color: var(--color-success);
}

.exchange-status:not(.connected) {
  color: var(--color-danger);
}

.exchange-status .status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  display: inline-block;
  position: relative;
  flex-shrink: 0;
  background: currentColor;
}

.exchange-status.connected .status-dot::after {
  content: '';
  position: absolute;
  inset: -3px;
  border-radius: 50%;
  background: var(--color-success);
  opacity: 0.3;
  animation: pulse 2s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { transform: scale(1); opacity: 0.3; }
  50% { transform: scale(1.4); opacity: 0; }
}

.exchange-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.exchange-actions .btn {
  width: 30px;
  height: 30px;
  padding: 0;
}

@media (max-width: 860px) {
  .exchange-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>

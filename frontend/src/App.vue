<template>
  <div class="app-layout" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <Sidebar />
    <main class="main-content">
      <div v-if="requiresLogin && !token" class="login-page">
        <form class="login-card" @submit.prevent="authenticate">
          <div class="login-head">
            <span class="login-icon">
              <Icons name="shield-alert" :size="22" />
            </span>
            <div>
              <h1 class="login-title">登录交易控制台</h1>
              <p class="login-desc">访问概览、实时交易、交易所配置与虚拟盘交易需要管理员权限</p>
            </div>
          </div>
          <div class="form-group">
            <label for="dashboard-password">管理员密码</label>
            <input
              id="dashboard-password"
              type="password"
              v-model="password"
              autocomplete="current-password"
              placeholder="请输入管理员密码"
              required
            />
          </div>
          <button class="btn btn-primary btn-lg login-submit" :disabled="busy">
            <Icons v-if="!busy" name="check" :size="16" />
            {{ busy ? '登录中...' : '登录' }}
          </button>
        </form>
      </div>
      <router-view v-else />
    </main>
    <Toast />
  </div>
</template>

<script setup lang="ts">
import Sidebar from './components/Sidebar.vue';
import Toast from './components/Toast.vue';
import Icons from './components/Icons.vue';
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { login, token } from '@shared/api';
import { useToast } from '@composables/useToast';
import { useLayout } from '@composables/useLayout';

const route = useRoute();
const requiresLogin = computed(() => ['overview', 'live', 'sandbox', 'exchanges', 'risk', 'monthly-returns'].includes(String(route.name)));
const password = ref('');
const busy = ref(false);
const { error } = useToast();
const { sidebarCollapsed } = useLayout();

async function authenticate() {
  busy.value = true;
  try {
    await login(password.value);
  } catch (e) {
    error((e as { error?: string }).error || '登录失败，请检查服务连接');
  } finally {
    password.value = '';
    busy.value = false;
  }
}
</script>

<style scoped>
.login-page {
  min-height: calc(100vh - 68px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px 0;
}

.login-card {
  width: min(420px, 100%);
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 28px;
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-lg);
}

.login-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.login-icon {
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--color-accent-subtle);
  border: 1px solid rgba(245, 166, 35, 0.22);
  border-radius: var(--radius-lg);
  color: var(--color-accent);
}

.login-title {
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.3;
}

.login-desc {
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--text-muted);
  line-height: 1.45;
}

.login-submit {
  width: 100%;
  margin-top: 2px;
}
</style>

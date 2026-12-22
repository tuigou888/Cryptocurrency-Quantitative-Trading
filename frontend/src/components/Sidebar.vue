<template>
  <aside class="sidebar" :class="{ collapsed: isCollapsed }">
    <div class="sidebar-header">
      <div class="sidebar-logo">
        <span class="logo-mark">
          <Icons name="layers" :size="18" />
        </span>
        <div v-if="!isCollapsed" class="logo-text-group">
          <span class="logo-text">CryptoQuant</span>
          <span class="logo-sub">量化交易终端</span>
        </div>
      </div>
      <button
        class="collapse-btn"
        @click="toggleSidebar"
        :title="isCollapsed ? '展开侧边栏' : '收起侧边栏'"
        :aria-label="isCollapsed ? '展开侧边栏' : '收起侧边栏'"
      >
        <Icons :name="isCollapsed ? 'chevron-right' : 'chevron-left'" :size="14" />
      </button>
    </div>

    <nav class="sidebar-nav" aria-label="主导航">
      <span v-if="!isCollapsed" class="nav-section-label">导航</span>
      <router-link
        v-for="item in navItems"
        :key="item.path"
        :to="item.path"
        :class="['nav-link', { active: route.path === item.path }]"
        :title="isCollapsed ? item.label : ''"
      >
        <span class="nav-icon">
          <Icons :name="item.icon" :size="18" />
        </span>
        <span v-if="!isCollapsed" class="nav-link-text">{{ item.label }}</span>
        <span v-if="!isCollapsed && item.badge" class="nav-badge">{{ item.badge }}</span>
      </router-link>
    </nav>

    <div class="sidebar-footer">
      <button
        class="theme-toggle"
        @click="toggleTheme"
        :title="theme === 'dark' ? '切换浅色' : '切换深色'"
      >
        <Icons :name="theme === 'dark' ? 'sun' : 'moon'" :size="15" />
        <span v-if="!isCollapsed">{{ theme === 'dark' ? '浅色模式' : '深色模式' }}</span>
      </button>
      <div class="system-status" v-if="!isCollapsed">
        <div class="status-dot-wrapper">
          <span class="status-dot"></span>
          <span class="status-text">系统运行中</span>
        </div>
      </div>
      <div class="version">v2.0.0</div>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useTheme } from '@composables/useTheme';
import { useLayout } from '@composables/useLayout';
import Icons, { type IconName } from './Icons.vue';

const route = useRoute();
const { theme, toggleTheme } = useTheme();
const { sidebarCollapsed, toggleSidebar } = useLayout();
const isCollapsed = computed(() => sidebarCollapsed.value);

const navItems: { path: string; label: string; icon: IconName; badge?: string }[] = [
  { path: '/', label: '概览', icon: 'home' },
  { path: '/backtest', label: '回测分析', icon: 'chart-line' },
  { path: '/compare', label: '交易分析', icon: 'bar-chart' },
  { path: '/risk', label: '风险分析', icon: 'shield-alert' },
  { path: '/monthly-returns', label: '月度收益', icon: 'calendar' },
  { path: '/live', label: '实时交易', icon: 'activity' },
  { path: '/exchanges', label: '交易所配置', icon: 'settings' },
  { path: '/sandbox', label: '虚拟盘交易', icon: 'flask' },
];
</script>

<style scoped>
.sidebar {
  position: fixed;
  left: 0;
  top: 0;
  width: var(--sidebar-width);
  height: 100vh;
  background: var(--bg-secondary);
  border-right: 1px solid var(--border-color-subtle);
  display: flex;
  flex-direction: column;
  z-index: var(--z-sidebar);
  overflow-y: auto;
  overflow-x: hidden;
  transition: width var(--transition-normal) var(--ease-out),
    background-color 0.3s ease, border-color 0.3s ease;
}

.sidebar::-webkit-scrollbar {
  width: 0;
}

.sidebar.collapsed {
  width: var(--sidebar-collapsed-width);
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 16px 14px;
  border-bottom: 1px solid var(--border-color-subtle);
  flex-shrink: 0;
}

.sidebar.collapsed .sidebar-header {
  flex-direction: column;
  padding: 14px 0 10px;
}

.sidebar-logo {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.logo-mark {
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 10px;
  background: var(--color-accent-subtle);
  border: 1px solid rgba(245, 166, 35, 0.22);
  color: var(--color-accent);
}

.logo-text-group {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.2;
}

.logo-text {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--text-primary);
  white-space: nowrap;
}

.logo-sub {
  margin-top: 3px;
  font-size: 10px;
  color: var(--text-muted);
  letter-spacing: 0.06em;
  white-space: nowrap;
}

.collapse-btn {
  width: 26px;
  height: 26px;
  flex-shrink: 0;
  background: transparent;
  border: 1px solid transparent;
  color: var(--text-muted);
  cursor: pointer;
  padding: 0;
  border-radius: var(--radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all var(--transition-fast) var(--ease-default);
}

.collapse-btn:hover {
  background: var(--bg-hover);
  color: var(--color-accent);
  border-color: var(--border-color);
}

.sidebar-nav {
  flex: 1;
  padding: 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  overflow-y: auto;
}

.sidebar.collapsed .sidebar-nav {
  padding: 10px 8px;
}

.nav-section-label {
  padding: 0 10px 6px;
  font-size: 10px;
  font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.1em;
}

.nav-link {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 11px;
  color: var(--text-secondary);
  text-decoration: none;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.3;
  transition: background-color var(--transition-fast) var(--ease-default),
    color var(--transition-fast) var(--ease-default),
    border-color var(--transition-fast) var(--ease-default);
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  position: relative;
  white-space: nowrap;
}

.nav-link:hover {
  color: var(--text-primary);
  background: var(--bg-hover);
}

.nav-link.active {
  color: var(--color-accent);
  background: var(--color-accent-subtle);
  border-color: rgba(245, 166, 35, 0.18);
  font-weight: 600;
}

.nav-link.active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 16px;
  background: var(--color-accent);
  border-radius: 0 2px 2px 0;
}

.nav-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 18px;
  height: 18px;
  opacity: 0.85;
}

.nav-link.active .nav-icon {
  opacity: 1;
}

.nav-link-text {
  overflow: hidden;
  text-overflow: ellipsis;
}

.nav-badge {
  margin-left: auto;
  background: var(--color-danger);
  color: #ffffff;
  font-size: 9px;
  font-weight: 700;
  padding: 2px 5px;
  border-radius: 8px;
  min-width: 16px;
  text-align: center;
  line-height: 1.2;
}

.sidebar.collapsed .nav-link {
  justify-content: center;
  padding: 10px 0;
}

.sidebar.collapsed .nav-link.active::before {
  display: none;
}

.sidebar-footer {
  padding: 12px 12px 14px;
  border-top: 1px solid var(--border-color-subtle);
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex-shrink: 0;
}

.theme-toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 34px;
  padding: 0 12px;
  background: transparent;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 12px;
  font-weight: 500;
  transition: all var(--transition-fast) var(--ease-default);
  white-space: nowrap;
}

.theme-toggle:hover {
  background: var(--color-accent-subtle);
  color: var(--color-accent);
  border-color: var(--color-accent);
}

.system-status {
  display: flex;
  align-items: center;
  justify-content: center;
}

.status-dot-wrapper {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 4px 10px;
  background: var(--color-success-subtle);
  border-radius: var(--radius-sm);
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-success);
  position: relative;
  flex-shrink: 0;
}

.status-dot::after {
  content: '';
  position: absolute;
  inset: -2px;
  border-radius: 50%;
  background: var(--color-success);
  opacity: 0.3;
  animation: pulse 2s ease-in-out infinite;
}

.status-text {
  font-size: 11px;
  color: var(--color-success);
  font-weight: 500;
}

.version {
  font-size: 10px;
  color: var(--text-disabled);
  text-align: center;
  font-family: var(--font-mono);
  letter-spacing: 0.04em;
}

.sidebar.collapsed .sidebar-footer {
  padding: 10px 8px;
}

.sidebar.collapsed .theme-toggle {
  width: 100%;
  padding: 0;
}

/* 响应式：窄屏固定为图标栏 */
@media (max-width: 860px) {
  .sidebar-header {
    flex-direction: column;
    padding: 12px 0 8px;
  }

  .collapse-btn,
  .logo-text-group,
  .nav-section-label,
  .nav-link-text,
  .nav-badge {
    display: none;
  }

  .sidebar-nav {
    padding: 8px;
  }

  .nav-link {
    justify-content: center;
    padding: 10px 0;
  }

  .nav-link.active::before {
    display: none;
  }

  .nav-icon {
    width: 20px;
    height: 20px;
  }

  .sidebar-footer {
    padding: 8px;
  }

  .theme-toggle {
    width: 100%;
    padding: 0;
  }

  .theme-toggle span,
  .system-status,
  .version {
    display: none;
  }
}
</style>

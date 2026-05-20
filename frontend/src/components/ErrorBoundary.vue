<script setup lang="ts">
import { onErrorCaptured, ref } from 'vue'

const props = defineProps<{
  fallback?: string
}>()

defineEmits<{
  retry: []
}>()

const error = ref<Error | null>(null)

onErrorCaptured((err, instance, info) => {
  error.value = err
  console.error('[ErrorBoundary] Caught error:', err, 'in', info)
  return false
})
</script>

<template>
  <div v-if="error" class="error-boundary">
    <div class="error-icon">⚠️</div>
    <h3>组件加载失败</h3>
    <p>{{ props.fallback || '该组件加载失败，请刷新页面重试' }}</p>
    <p class="error-detail">{{ error.message }}</p>
    <button @click="$emit('retry')" class="retry-btn">重试</button>
  </div>
  <slot v-else />
</template>

<style scoped>
.error-boundary {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 2rem;
  background: var(--bg-tertiary, #1e293b);
  border: 1px solid var(--border-color, #334155);
  border-radius: var(--radius-lg, 12px);
  text-align: center;
}
.error-icon { font-size: 3rem; margin-bottom: 1rem; }
h3 { color: var(--color-danger, #ef4444); margin: 0.5rem 0; }
p { color: var(--text-secondary, #94a3b8); margin: 0.25rem 0; }
.error-detail { font-size: 0.875rem; color: var(--text-muted, #64748b); font-family: monospace; }
.retry-btn {
  margin-top: 1rem;
  padding: 0.5rem 1.5rem;
  background: var(--color-info, #3b82f6);
  color: white;
  border: none;
  border-radius: var(--radius-md, 8px);
  cursor: pointer;
}
</style>

<template>
  <div class="metric-card" :class="toneClass">
    <div class="metric-label">{{ label }}</div>
    <div :class="['metric-value', valueClass]">
      <span class="metric-value-text">{{ displayValue }}</span>
      <span v-if="displayUnit" class="unit">{{ displayUnit }}</span>
    </div>
    <div
      v-if="delta !== undefined && delta !== null && delta !== 0"
      :class="['metric-delta', deltaClass]"
    >
      <Icons :name="delta > 0 ? 'arrow-up' : 'arrow-down'" :size="13" class="metric-delta-icon" />
      <span>{{ Math.abs(delta).toFixed(2) }}%</span>
    </div>
    <div v-else-if="delta === 0" class="metric-delta neutral">
      <Icons name="minus" :size="13" class="metric-delta-icon" />
      <span>0.00%</span>
    </div>
    <div v-if="hint" class="metric-hint">{{ hint }}</div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import Icons from './Icons.vue';

type MetricTone = 'default' | 'positive' | 'negative' | 'warning' | 'accent';

const props = withDefaults(
  defineProps<{
    label: string;
    value: number | string | null | undefined;
    type?: 'number' | 'currency' | 'percent';
    delta?: number;
    tone?: MetricTone;
    hint?: string;
    decimals?: number;
  }>(),
  {
    type: 'number',
    delta: undefined,
    tone: 'default',
    hint: '',
    decimals: undefined,
  },
);

const displayValue = computed(() => {
  if (props.value == null || props.value === '') return '--';
  if (typeof props.value === 'string') return props.value;

  const num = props.value;
  if (!Number.isFinite(num)) return '--';

  switch (props.type) {
    case 'currency': {
      const digits = props.decimals ?? 2;
      return new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(num);
    }
    case 'percent':
      return num.toFixed(props.decimals ?? 2);
    default: {
      if (props.decimals !== undefined) {
        return new Intl.NumberFormat('en-US', {
          minimumFractionDigits: props.decimals,
          maximumFractionDigits: props.decimals,
        }).format(num);
      }
      return new Intl.NumberFormat('en-US', {
        minimumFractionDigits: 0,
        maximumFractionDigits: 6,
      }).format(num);
    }
  }
});

const displayUnit = computed(() => (props.type === 'percent' ? '%' : ''));

const toneClass = computed(() => (props.tone === 'default' ? '' : `tone-${props.tone}`));

const valueClass = computed(() => (props.tone === 'default' ? '' : props.tone));

const deltaClass = computed(() => {
  if (props.delta == null || props.delta === 0) return 'neutral';
  return props.delta > 0 ? 'positive' : 'negative';
});
</script>

<style scoped>
.metric-value.tone-warning,
.metric-value.warning {
  color: var(--color-warning);
}

.metric-value.tone-accent,
.metric-value.accent {
  color: var(--color-accent);
}
</style>

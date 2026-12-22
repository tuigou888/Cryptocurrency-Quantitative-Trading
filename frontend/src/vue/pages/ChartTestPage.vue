<template>
  <div class="page-container">
    <header class="page-header">
      <div class="page-header-main">
        <span class="page-header-icon">
          <Icons name="chart-line" :size="21" />
        </span>
        <div>
          <h1 class="page-title">图表测试</h1>
          <p class="page-subtitle">K 线与月度收益图表渲染测试</p>
        </div>
      </div>
    </header>

    <div class="controls">
      <button class="btn btn-primary" @click="startAutoUpdate" :disabled="isAutoUpdating">
        <Icons name="zap" :size="16" />
        {{ isAutoUpdating ? '自动更新中...' : '开始自动更新' }}
      </button>
      <button class="btn btn-secondary" @click="stopAutoUpdate" :disabled="!isAutoUpdating">
        <Icons name="x" :size="16" />
        停止更新
      </button>
      <button class="btn btn-ghost" @click="generateNewData">
        <Icons name="refresh-cw" :size="16" />
        手动刷新
      </button>
      <div class="update-info">
        <span class="update-chip">已更新: {{ updateCount }} 次</span>
        <span class="update-chip">间隔: {{ updateInterval }}ms</span>
      </div>
    </div>

    <div class="metrics-row">
      <MetricCard label="当前价格" :value="currentPrice" type="currency" :delta="priceDelta" />
      <MetricCard
        label="今日涨跌"
        :value="dailyReturn"
        type="percent"
        :tone="signTone(dailyReturn)"
      />
      <MetricCard
        label="本月收益"
        :value="monthlyReturn"
        type="percent"
        :tone="signTone(monthlyReturn)"
      />
      <MetricCard label="夏普比率" :value="sharpeRatio" />
    </div>

    <div class="charts-row">
      <div class="chart-box">
        <PlotlyChart :chart="klineChart" title="K线走势" :style="chartStyle" />
      </div>
      <div class="chart-box">
        <PlotlyChart :chart="monthlyChart" title="月度收益" :style="chartStyle" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue';
import PlotlyChart from '@components/PlotlyChart.vue';
import MetricCard from '@components/MetricCard.vue';
import Icons from '@components/Icons.vue';

interface PlotlyChartSpec {
  data: Record<string, unknown>[]
  layout: Record<string, unknown>
}

const klineChart = ref<PlotlyChartSpec | null>(null);
const monthlyChart = ref<PlotlyChartSpec | null>(null);
const currentPrice = ref(0);
const priceDelta = ref(0);
const dailyReturn = ref(0);
const monthlyReturn = ref(0);
const sharpeRatio = ref(0);
const isAutoUpdating = ref(false);
const updateCount = ref(0);
const updateInterval = 3000;
let updateTimer: number | null = null;

const chartStyle = { width: '100%', height: '360px' };

function cssVar(name: string, fallback: string): string {
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return val || fallback;
}

function signTone(value: number): 'positive' | 'negative' | 'default' {
  if (value > 0) return 'positive';
  if (value < 0) return 'negative';
  return 'default';
}

function generateDates(startDate: string, days: number): string[] {
  const dates: string[] = [];
  const current = new Date(startDate);
  for (let i = 0; i < days; i++) {
    dates.push(current.toISOString().split('T')[0]);
    current.setDate(current.getDate() + 1);
  }
  return dates;
}

function generateKlineData(): PlotlyChartSpec {
  const dates = generateDates('2024-01-01', 120);
  const opens: number[] = [];
  const highs: number[] = [];
  const lows: number[] = [];
  const closes: number[] = [];
  const volumes: number[] = [];

  let price = 42000 + Math.random() * 5000;
  for (let i = 0; i < dates.length; i++) {
    const change = (Math.random() - 0.48) * 800;
    const open = price;
    const close = price + change;
    const high = Math.max(open, close) + Math.random() * 400;
    const low = Math.min(open, close) - Math.random() * 400;
    const volume = 15000 + Math.random() * 20000;

    opens.push(parseFloat(open.toFixed(2)));
    highs.push(parseFloat(high.toFixed(2)));
    lows.push(parseFloat(low.toFixed(2)));
    closes.push(parseFloat(close.toFixed(2)));
    volumes.push(parseFloat(volume.toFixed(2)));

    price = close;
  }

  const positive = cssVar('--color-long', '#3fb950');
  const negative = cssVar('--color-short', '#f85149');

  return {
    data: [
      {
        x: dates,
        close: closes,
        decreasing: { line: { color: negative } },
        high: highs,
        increasing: { line: { color: positive } },
        line: { color: positive, width: 1 },
        low: lows,
        open: opens,
        type: 'candlestick',
        name: 'BTC/USDT',
        xaxis: 'x',
        yaxis: 'y',
      },
      {
        x: dates,
        y: volumes,
        type: 'bar',
        name: '成交量',
        marker: { color: cssVar('--color-chart-line', '#58a6ff') },
        opacity: 0.35,
        xaxis: 'x',
        yaxis: 'y2',
      },
    ],
    layout: {
      margin: { l: 58, r: 18, t: 16, b: 40 },
      xaxis: {
        domain: [0, 1],
        rangeslider: { visible: false },
      },
      yaxis: {
        domain: [0.34, 1],
        tickprefix: '$',
      },
      yaxis2: {
        domain: [0, 0.24],
        showgrid: false,
      },
      showlegend: true,
      legend: {
        x: 0.01,
        y: 0.99,
        xanchor: 'left',
        yanchor: 'top',
        orientation: 'h',
      },
    },
  };
}

function generateMonthlyData(): PlotlyChartSpec {
  const months = ['2024-01', '2024-02', '2024-03', '2024-04', '2024-05', '2024-06',
                  '2024-07', '2024-08', '2024-09', '2024-10', '2024-11', '2024-12'];

  const returns: number[] = [];
  for (let i = 0; i < 12; i++) {
    returns.push(parseFloat((Math.random() * 40 - 15).toFixed(2)));
  }

  const positive = cssVar('--color-long', '#3fb950');
  const negative = cssVar('--color-short', '#f85149');
  const colors = returns.map(r => r >= 0 ? positive : negative);
  const textColor = cssVar('--text-secondary', '#b8c4d6');

  return {
    data: [
      {
        x: months,
        y: returns,
        type: 'bar',
        name: '月度收益率',
        marker: { color: colors },
        text: returns.map(r => `${r.toFixed(1)}%`),
        textposition: 'outside',
        textfont: { size: 11, color: textColor, family: 'JetBrains Mono, monospace' },
        hovertemplate: '<b>%{x}</b><br>收益率: %{y:.2f}%<extra></extra>',
      },
    ],
    layout: {
      margin: { l: 58, r: 18, t: 24, b: 40 },
      xaxis: {
        showgrid: false,
      },
      yaxis: {
        ticksuffix: '%',
        zeroline: true,
      },
      showlegend: false,
      bargap: 0.3,
    },
  };
}

function generateNewData() {
  klineChart.value = generateKlineData();
  monthlyChart.value = generateMonthlyData();

  const lastKline = klineChart.value?.data[0] as Record<string, unknown>;
  const closes = lastKline?.close as number[];
  currentPrice.value = closes[closes.length - 1];

  const dailyChange = (Math.random() - 0.48) * 5;
  dailyReturn.value = parseFloat(dailyChange.toFixed(2));

  const monthlyData = monthlyChart.value?.data[0] as Record<string, unknown>;
  const yData = monthlyData?.y as number[];
  monthlyReturn.value = yData[yData.length - 1];

  priceDelta.value = dailyReturn.value;
  sharpeRatio.value = parseFloat((Math.random() * 2 + 0.5).toFixed(2));

  updateCount.value++;
}

function startAutoUpdate() {
  if (isAutoUpdating.value) return;
  isAutoUpdating.value = true;
  updateTimer = window.setInterval(() => {
    generateNewData();
  }, updateInterval);
}

function stopAutoUpdate() {
  if (updateTimer) {
    clearInterval(updateTimer);
    updateTimer = null;
  }
  isAutoUpdating.value = false;
}

onMounted(() => {
  generateNewData();
});

onBeforeUnmount(() => {
  stopAutoUpdate();
});
</script>

<style scoped>
.update-info {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  flex-wrap: wrap;
}

.update-chip {
  display: inline-flex;
  align-items: center;
  height: 38px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-color-subtle);
  font-size: 11.5px;
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

@media (max-width: 860px) {
  .update-info {
    margin-left: 0;
  }
}
</style>

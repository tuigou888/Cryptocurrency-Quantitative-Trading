from pathlib import Path

import plotly
from flask import Blueprint, render_template_string, send_file

bp = Blueprint("pages", __name__)

HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CryptoQuant 量化交易仪表盘</title>
<script src="/api/assets/plotly.min.js"></script>
<style>
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0d0d1a; color: #e0e0f0; }
.sidebar { position:fixed; left:0; top:0; width:220px; height:100vh; background:#13132a; border-right:1px solid #2a2a4a; padding:20px 0; z-index:100; }
.sidebar h2 { text-align:center; padding:10px; font-size:18px; color:#00d4aa; border-bottom:1px solid #2a2a4a; margin-bottom:10px; }
.sidebar a { display:block; padding:12px 24px; color:#8888aa; text-decoration:none; font-size:14px; transition:all .2s; border-left:3px solid transparent; }
.sidebar a:hover, .sidebar a.active { color:#00d4aa; background:rgba(0,212,170,0.08); border-left-color:#00d4aa; }
.main { margin-left:220px; padding:24px 32px; min-height:100vh; }
.page { display:none; }
.page.active { display:block; }
h1 { font-size:24px; margin-bottom:20px; color:#e0e0f0; }
h2 { font-size:18px; margin:16px 0 12px; color:#c0c0d0; }
.metrics-row { display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:16px; margin-bottom:24px; }
.metric-card { background:linear-gradient(135deg,#1e1e2e,#2d2d44); border-radius:12px; padding:20px; border:1px solid #3d3d5c; }
.metric-card .label { font-size:13px; color:#8888aa; margin-bottom:6px; }
.metric-card .value { font-size:26px; font-weight:700; }
.metric-card .delta { font-size:13px; margin-top:4px; }
.positive { color:#00d4aa; }
.negative { color:#ff4757; }
.neutral { color:#ffa502; }
.charts-row { display:grid; grid-template-columns:1fr 1fr; gap:20px; margin-bottom:24px; }
.chart-box { background:#1a1a2e; border-radius:12px; padding:16px; border:1px solid #2a2a4a; }
.chart-full { grid-column:1/-1; }
table { width:100%; border-collapse:collapse; background:#1a1a2e; border-radius:8px; overflow:hidden; margin-top:12px; }
th { background:#2a2a4a; padding:10px 14px; text-align:left; font-size:13px; color:#8888aa; }
td { padding:10px 14px; border-top:1px solid #2a2a3a; font-size:13px; }
tr:hover td { background:rgba(0,212,170,0.04); }
.btn { padding:10px 24px; border:none; border-radius:8px; cursor:pointer; font-size:14px; font-weight:600; transition:all .2s; }
.btn-primary { background:#00d4aa; color:#0d0d1a; }
.btn-primary:hover { background:#00e8bb; }
.controls { display:flex; gap:12px; flex-wrap:wrap; align-items:center; margin-bottom:20px; }
.controls label { font-size:13px; color:#8888aa; }
.controls select, .controls input { background:#1e1e2e; color:#e0e0f0; border:1px solid #3d3d5c; border-radius:6px; padding:6px 12px; font-size:13px; }
.controls select:focus, .controls input:focus { outline:none; border-color:#00d4aa; }
.loading { text-align:center; padding:40px; color:#8888aa; }
.form-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:16px; background:#1a1a2e; border-radius:12px; padding:20px; border:1px solid #2a2a4a; }
.form-group { display:flex; flex-direction:column; gap:6px; }
.form-group label { font-size:13px; color:#8888aa; font-weight:500; }
.form-group input, .form-group select { background:#13132a; color:#e0e0f0; border:1px solid #3d3d5c; border-radius:6px; padding:8px 12px; font-size:13px; }
.form-group input:focus, .form-group select:focus { outline:none; border-color:#00d4aa; }
.exchange-card { background:linear-gradient(135deg,#1e1e2e,#2d2d44); border-radius:12px; padding:20px; border:1px solid #3d3d5c; margin-bottom:12px; display:flex; justify-content:space-between; align-items:center; }
.exchange-info { flex:1; }
.exchange-info h3 { font-size:16px; color:#e0e0f0; margin-bottom:8px; }
.exchange-info p { font-size:13px; color:#8888aa; margin:2px 0; }
.exchange-actions { display:flex; gap:8px; }
.btn-sm { padding:6px 14px; font-size:12px; border:none; border-radius:6px; cursor:pointer; }
.btn-test { background:#4a90d9; color:#fff; }
.btn-edit { background:#ffa502; color:#0d0d1a; }
.btn-del { background:#ff4757; color:#fff; }
.alert { padding:12px 16px; border-radius:8px; margin-bottom:12px; font-size:13px; }
.alert-success { background:rgba(0,212,170,0.15); border:1px solid #00d4aa; color:#00d4aa; }
.alert-error { background:rgba(255,71,87,0.15); border:1px solid #ff4757; color:#ff4757; }
.badge { display:inline-block; padding:2px 8px; border-radius:4px; font-size:11px; font-weight:600; }
.badge-sandbox { background:rgba(255,165,2,0.2); color:#ffa502; }
.badge-live { background:rgba(0,212,170,0.2); color:#00d4aa; }
</style>
</head>
<body>
<div class="sidebar">
  <h2>📊 CryptoQuant</h2>
  <a href="#" class="active" onclick="showPage('overview')">🏠 概览</a>
  <a href="#" onclick="showPage('backtest')">📈 回测分析</a>
  <a href="#" onclick="showPage('compare')">💰 交易分析</a>
  <a href="#" onclick="showPage('risk')">⚠️ 风险分析</a>
  <a href="#" onclick="showPage('live')">🔄 实时交易</a>
  <a href="#" onclick="showPage('exchanges')">⚙️ 交易所配置</a>
  <a href="#" onclick="showPage('sandbox')">🧪 虚拟盘交易</a>
</div>
<div class="main">
  <form id="trade-login" hidden onsubmit="loginTrading(event)">
    <h1>登录交易控制台</h1>
    <input id="dashboard-password" type="password" autocomplete="current-password" placeholder="管理员密码" required>
    <button class="btn btn-primary">登录</button>
  </form>
  <!-- Overview -->
  <div id="page-overview" class="page active">
    <h1>🏠 量化交易概览</h1>
    <div class="metrics-row" id="overview-metrics"></div>
    <div class="charts-row">
      <div class="chart-box chart-full"><h2>📈 权益曲线</h2><div id="chart-equity"></div></div>
    </div>
    <div class="charts-row">
      <div class="chart-box"><h2>📊 K线走势</h2><div id="chart-kline"></div></div>
      <div class="chart-box"><h2>📊 月度收益</h2><div id="chart-monthly"></div></div>
    </div>
  </div>
  <!-- Backtest -->
  <div id="page-backtest" class="page">
    <h1>📈 回测分析</h1>
    <div class="controls">
      <label>策略</label>
      <select id="bt-strategy"><option value="ma_cross">MA均线交叉</option><option value="rsi">RSI超买超卖</option><option value="grid">网格交易</option></select>
      <label>天数</label><input id="bt-days" type="number" value="180" min="30" max="365">
      <label>资金</label><input id="bt-capital" type="number" value="10000" min="100">
      <label>手续费</label><input id="bt-commission" type="number" value="0.001" step="0.0001">
      <label>滑点</label><input id="bt-slippage" type="number" value="0.0005" step="0.0001">
      <button class="btn btn-primary" onclick="runBacktest()">🚀 运行回测</button>
    </div>
    <div id="bt-params-ma" class="controls">
      <label>快线</label><input id="bt-fast" type="number" value="10">
      <label>慢线</label><input id="bt-slow" type="number" value="30">
    </div>
    <div id="bt-params-rsi" class="controls" style="display:none">
      <label>周期</label><input id="bt-rsi-period" type="number" value="14">
      <label>超卖</label><input id="bt-oversold" type="number" value="30">
      <label>超买</label><input id="bt-overbought" type="number" value="70">
    </div>
    <div id="bt-params-grid" class="controls" style="display:none">
      <label>网格数</label><input id="bt-grid-num" type="number" value="10">
      <label>范围%</label><input id="bt-grid-range" type="number" value="0.05" step="0.01">
    </div>
    <div class="metrics-row" id="bt-metrics"></div>
    <div class="charts-row">
      <div class="chart-box"><h2>权益曲线</h2><div id="bt-chart-equity"></div></div>
      <div class="chart-box"><h2>回撤曲线</h2><div id="bt-chart-drawdown"></div></div>
    </div>
    <div class="charts-row">
      <div class="chart-box"><h2>累计盈亏</h2><div id="bt-chart-pnl"></div></div>
      <div class="chart-box"><h2>盈亏分布</h2><div id="bt-chart-dist"></div></div>
    </div>
    <h2>📝 交易明细</h2>
    <div id="bt-trades-table"></div>
  </div>
  <!-- Compare -->
  <div id="page-compare" class="page">
    <h1>💰 交易分析 — 策略对比</h1>
    <div id="compare-table"></div>
    <div class="charts-row">
      <div class="chart-box"><h2>收益率对比</h2><div id="cmp-chart-return"></div></div>
      <div class="chart-box"><h2>夏普比率对比</h2><div id="cmp-chart-sharpe"></div></div>
    </div>
    <div class="charts-row">
      <div class="chart-box chart-full"><h2>权益曲线对比</h2><div id="cmp-chart-equity"></div></div>
    </div>
    <div class="charts-row">
      <div class="chart-box"><h2>胜率对比</h2><div id="cmp-chart-winrate"></div></div>
      <div class="chart-box"><h2>最大回撤对比</h2><div id="cmp-chart-drawdown"></div></div>
    </div>
  </div>
  <!-- Risk -->
  <div id="page-risk" class="page">
    <h1>⚠️ 风险分析</h1>
    <div class="metrics-row" id="risk-metrics"></div>
    <div class="charts-row">
      <div class="chart-box"><h2>📉 回撤曲线</h2><div id="risk-chart-dd"></div></div>
      <div class="chart-box"><h2>回撤分布</h2><div id="risk-chart-dd-dist"></div></div>
    </div>
    <div class="charts-row">
      <div class="chart-box"><h2>收益率分布</h2><div id="risk-chart-ret-dist"></div></div>
      <div class="chart-box"><h2>滚动夏普比率</h2><div id="risk-chart-rolling-sharpe"></div></div>
    </div>
    <h2>📋 风险指标汇总</h2>
    <div id="risk-table"></div>
  </div>
  <!-- Live -->
  <div id="page-live" class="page">
    <h1>🔄 实时交易</h1>
    <div class="controls">
      <label>策略</label>
      <select id="live-strategy"><option value="ma_cross">MA均线交叉</option><option value="rsi">RSI超买超卖</option><option value="grid">网格交易</option></select>
      <label>市场</label><select id="live-market"><option value="spot">现货</option><option value="swap">合约</option></select>
      <button class="btn btn-primary" onclick="loadLive()">🔄 刷新数据</button>
    </div>
    <div class="metrics-row" id="live-metrics"></div>
    <div class="charts-row">
      <div class="chart-box chart-full"><h2>📈 价格走势</h2><div id="live-chart-price"></div></div>
    </div>
    <h2>📋 最近交易记录</h2>
    <div id="live-trades-table"></div>
    <h2>⚠️ 风控状态</h2>
    <div class="metrics-row" id="live-risk-metrics"></div>
  </div>
  <!-- Exchange Config -->
  <div id="page-exchanges" class="page">
    <h1>⚙️ 交易所API配置</h1>
    <div class="controls">
      <button class="btn btn-primary" onclick="showAddExchange()">➕ 添加交易所</button>
      <button class="btn btn-primary" onclick="loadExchanges()">🔄 刷新</button>
    </div>
    <div id="exchange-list"></div>
    <div id="exchange-form" style="display:none">
      <h2 id="exchange-form-title">添加交易所</h2>
      <div class="form-grid">
        <div class="form-group">
          <label>配置名称 (唯一ID)</label>
          <input id="ex-config-id" type="text" placeholder="my_okx">
        </div>
        <div class="form-group">
          <label>交易所</label>
          <select id="ex-exchange-id"></select>
        </div>
        <div class="form-group">
          <label>API Key</label>
          <input id="ex-api-key" type="text" placeholder="输入API Key">
        </div>
        <div class="form-group">
          <label>Secret</label>
          <input id="ex-secret" type="password" placeholder="输入Secret">
        </div>
        <div class="form-group" id="ex-password-group" style="display:none">
          <label>Passphrase (OKX)</label>
          <input id="ex-password" type="password" placeholder="输入Passphrase">
        </div>
        <div class="form-group">
          <label>市场类型</label>
          <select id="ex-market-type" onchange="toggleLeverageFields()"><option value="spot">现货</option><option value="swap">永续合约</option></select>
        </div>
        <div class="form-group ex-derivative-field">
          <label>杠杆倍数 (1-125)</label>
          <input id="ex-leverage" type="number" min="1" max="125" step="1" value="1">
        </div>
        <div class="form-group ex-derivative-field">
          <label>保证金模式</label>
          <select id="ex-margin-mode"><option value="cross">全仓 (cross)</option><option value="isolated">逐仓 (isolated)</option></select>
        </div>
        <div class="form-group ex-derivative-field">
          <label>持仓模式</label>
          <select id="ex-position-mode"><option value="net">单向持仓 (net)</option><option value="hedge">双向持仓 (hedge)</option></select>
        </div>
        <div class="form-group">
          <label>默认下单类型</label>
          <select id="ex-order-type"><option value="market">市价 (market)</option><option value="limit">限价 (limit)</option></select>
        </div>
        <div class="form-group">
          <label>沙箱模式 (测试网)</label>
          <select id="ex-sandbox"><option value="true">✅ 启用 (虚拟盘)</option><option value="false">❌ 禁用 (实盘)</option></select>
        </div>
        <div class="form-group">
          <label>请求频率限制 (ms)</label>
          <input id="ex-rate-limit" type="number" value="1000">
        </div>
      </div>
      <div class="controls" style="margin-top:16px">
        <button class="btn btn-primary" onclick="saveExchange()">💾 保存配置</button>
        <button class="btn" onclick="hideExchangeForm()" style="background:#3d3d5c;color:#e0e0f0">取消</button>
        <button class="btn" onclick="testConnection()" style="background:#4a90d9;color:#fff">🔌 测试连接</button>
      </div>
      <div id="ex-test-result" style="margin-top:12px"></div>
    </div>
  </div>
  <!-- Sandbox Trading -->
  <div id="page-sandbox" class="page">
    <h1>🧪 虚拟盘交易 (沙箱/测试网)</h1>
    <div class="controls">
      <label>选择交易所配置</label>
      <select id="sb-config"></select>
      <button class="btn btn-primary" onclick="loadSandbox()">🔄 加载账户</button>
    </div>
    <div id="sandbox-warning" style="display:none;background:rgba(255,165,2,0.1);border:1px solid #ffa502;border-radius:8px;padding:12px;margin-bottom:16px">
      ⚠️ <strong>沙箱模式</strong>：当前使用交易所测试网，资金为虚拟资金，不会影响真实账户。
    </div>
    <div class="metrics-row" id="sb-balance"></div>
    <h2>📝 下单</h2>
    <div class="form-grid" style="grid-template-columns:repeat(5,1fr)">
      <div class="form-group">
        <label>交易对</label>
        <input id="sb-symbol" type="text" value="BTC/USDT">
      </div>
      <div class="form-group">
        <label>方向</label>
        <select id="sb-side"><option value="buy">买入</option><option value="sell">卖出</option></select>
      </div>
      <div class="form-group">
        <label>类型</label>
        <select id="sb-type"><option value="market">市价</option><option value="limit">限价</option></select>
      </div>
      <div class="form-group">
        <label>数量</label>
        <input id="sb-amount" type="number" value="0.001" step="0.001">
      </div>
      <div class="form-group">
        <label>价格 (限价)</label>
        <input id="sb-price" type="number" placeholder="限价单填写">
      </div>
    </div>
    <div class="controls" style="margin-top:12px">
      <button class="btn btn-primary" onclick="placeOrder()" style="background:#00d4aa">📈 买入</button>
      <button class="btn" onclick="placeOrder()" style="background:#ff4757;color:#fff" id="btn-sell">📉 卖出</button>
    </div>
    <div id="sb-order-result" style="margin-top:12px"></div>
    <h2>📋 当前挂单</h2>
    <div id="sb-open-orders"></div>
    <h2>📊 持仓</h2>
    <div id="sb-positions"></div>
    <h2>📜 最近交易</h2>
    <div id="sb-trade-history"></div>
  </div>
</div>

<script>
let tradeToken = '';
let currentPage = 'overview';

async function loginTrading(event) {
  event.preventDefault();
  const input = document.getElementById('dashboard-password');
  const body = JSON.stringify({username: 'admin', password: input.value});
  input.value = '';
  const response = await fetch('/api/auth/login', {
    method: 'POST', headers: {'Content-Type':'application/json'}, body
  });
  const result = await response.json();
  if (!result.token) return alert(result.error || '登录失败');
  tradeToken = result.token;
  showPage(currentPage);
}

async function tradeFetch(url, options = {}) {
  const headers = {...options.headers, Authorization: 'Bearer ' + tradeToken};
  const response = await fetch(url, {...options, headers});
  if (response.status === 401) {
    tradeToken = '';
    showPage(currentPage);
    throw new Error('登录已过期');
  }
  return response;
}

function showPage(name) {
  currentPage = name;
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.sidebar a').forEach(a => a.classList.remove('active'));
  const login = document.getElementById('trade-login');
  login.hidden = Boolean(tradeToken) || !['exchanges', 'sandbox'].includes(name);
  document.querySelector('.sidebar a[onclick*="' + name + '"]').classList.add('active');
  if (!login.hidden) return;
  document.getElementById('page-' + name).classList.add('active');
  if (name === 'overview') loadOverview();
  if (name === 'compare') loadCompare();
  if (name === 'risk') loadRisk();
  if (name === 'exchanges') loadExchanges();
  if (name === 'sandbox') loadSandboxConfigs();
}

function renderChart(divId, chartJson) {
  Plotly.newPlot(document.getElementById(divId), chartJson.data, chartJson.layout, {responsive:true, displaylogo:false});
}

function metricCard(label, value, cls) {
  return '<div class="metric-card"><div class="label">' + label + '</div><div class="value ' + cls + '">' + value + '</div></div>';
}

function buildTable(data, cols) {
  if (!data || !data.length) return '<p style="color:#8888aa">暂无数据</p>';
  let html = '<table><tr>';
  cols.forEach(c => html += '<th>' + c.label + '</th>');
  html += '</tr>';
  data.forEach(row => {
    html += '<tr>';
    cols.forEach(c => {
      let v = row[c.key];
      let cls = '';
      if (c.color === 'pnl') cls = v >= 0 ? 'positive' : 'negative';
      html += '<td class="' + cls + '">' + v + '</td>';
    });
    html += '</tr>';
  });
  html += '</table>';
  return html;
}

async function readChartResponse(response) {
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || '图表加载失败');
  return body;
}

function loadOverview() {
  fetch('/api/overview').then(readChartResponse).then(d => {
    let m = d.metrics;
    document.getElementById('overview-metrics').innerHTML =
      metricCard('总收益率', m.total_return_pct + '%', m.total_return_pct>=0?'positive':'negative') +
      metricCard('夏普比率', m.sharpe_ratio, m.sharpe_ratio>1?'positive':'neutral') +
      metricCard('最大回撤', '-' + m.max_drawdown_pct + '%', 'negative') +
      metricCard('胜率', m.win_rate + '%', m.win_rate>=50?'positive':'negative') +
      metricCard('盈利因子', m.profit_factor, m.profit_factor>1?'positive':'negative') +
      metricCard('总交易', m.total_trades, 'neutral') +
      metricCard('平均盈利', '$' + m.avg_profit, 'positive') +
      metricCard('平均亏损', '$' + m.avg_loss, 'negative');
    renderChart('chart-equity', d.equity_chart);
    renderChart('chart-kline', d.kline_chart);
    renderChart('chart-monthly', d.monthly_chart);
  }).catch(error => alert(error.message));
}

function runBacktest() {
  let sid = document.getElementById('bt-strategy').value;
  let params = {};
  if (sid === 'ma_cross') { params.fast_period = document.getElementById('bt-fast').value; params.slow_period = document.getElementById('bt-slow').value; }
  if (sid === 'rsi') { params.period = document.getElementById('bt-rsi-period').value; params.oversold = document.getElementById('bt-oversold').value; params.overbought = document.getElementById('bt-overbought').value; }
  if (sid === 'grid') { params.grid_num = document.getElementById('bt-grid-num').value; params.grid_range_pct = document.getElementById('bt-grid-range').value; }
  fetch('/api/backtest', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({ strategy:sid, days:+document.getElementById('bt-days').value, capital:+document.getElementById('bt-capital').value, commission:+document.getElementById('bt-commission').value, slippage:+document.getElementById('bt-slippage').value, params:params })
  }).then(readChartResponse).then(d => {
    let m = d.metrics;
    document.getElementById('bt-metrics').innerHTML =
      metricCard('总收益率', m.total_return_pct+'%', m.total_return_pct>=0?'positive':'negative') +
      metricCard('夏普比率', m.sharpe_ratio, m.sharpe_ratio>1?'positive':'neutral') +
      metricCard('最大回撤', '-'+m.max_drawdown_pct+'%', 'negative') +
      metricCard('胜率', m.win_rate+'%', m.win_rate>=50?'positive':'negative') +
      metricCard('盈利因子', m.profit_factor, m.profit_factor>1?'positive':'negative') +
      metricCard('初始资金', '$'+m.initial_capital, 'neutral') +
      metricCard('最终资金', '$'+m.final_capital, m.final_capital>=m.initial_capital?'positive':'negative') +
      metricCard('平均盈利', '$'+m.avg_profit, 'positive') +
      metricCard('平均亏损', '$'+m.avg_loss, 'negative') +
      metricCard('总交易', m.total_trades, 'neutral');
    renderChart('bt-chart-equity', d.equity_chart);
    renderChart('bt-chart-drawdown', d.drawdown_chart);
    renderChart('bt-chart-pnl', d.pnl_chart);
    renderChart('bt-chart-dist', d.dist_chart);
    document.getElementById('bt-trades-table').innerHTML = buildTable(d.trades, [
      {key:'id',label:'序号'},{key:'side',label:'方向'},{key:'entry_time',label:'入场时间'},{key:'exit_time',label:'出场时间'},
      {key:'entry_price',label:'入场价'},{key:'exit_price',label:'出场价'},{key:'pnl',label:'盈亏',color:'pnl'},{key:'pnl_pct',label:'收益率',color:'pnl'}
    ]);
  }).catch(error => alert(error.message));
}

document.getElementById('bt-strategy').addEventListener('change', function() {
  document.getElementById('bt-params-ma').style.display = this.value==='ma_cross'?'flex':'none';
  document.getElementById('bt-params-rsi').style.display = this.value==='rsi'?'flex':'none';
  document.getElementById('bt-params-grid').style.display = this.value==='grid'?'flex':'none';
});

function loadCompare() {
  fetch('/api/compare').then(readChartResponse).then(d => {
    document.getElementById('compare-table').innerHTML = buildTable(d.compare, [
      {key:'name',label:'策略'},{key:'total_return_pct',label:'收益率',color:'pnl'},{key:'sharpe_ratio',label:'夏普'},
      {key:'max_drawdown_pct',label:'最大回撤'},{key:'win_rate',label:'胜率'},{key:'profit_factor',label:'盈利因子'},
      {key:'total_trades',label:'总交易'},{key:'avg_profit',label:'平均盈利'},{key:'avg_loss',label:'平均亏损'}
    ]);
    renderChart('cmp-chart-return', d.return_chart);
    renderChart('cmp-chart-sharpe', d.sharpe_chart);
    renderChart('cmp-chart-equity', d.equity_chart);
    renderChart('cmp-chart-winrate', d.winrate_chart);
    renderChart('cmp-chart-drawdown', d.drawdown_chart);
  }).catch(error => alert(error.message));
}

function loadRisk() {
  fetch('/api/risk').then(readChartResponse).then(d => {
    let s = d.summary;
    document.getElementById('risk-metrics').innerHTML =
      metricCard('最大回撤', '-'+s.max_drawdown_pct+'%', 'negative') +
      metricCard('VaR (95%)', s.var_95+'%', 'negative') +
      metricCard('CVaR (95%)', s.cvar_95+'%', 'negative') +
      metricCard('年化波动率', s.volatility+'%', 'neutral');
    renderChart('risk-chart-dd', d.drawdown_chart);
    renderChart('risk-chart-dd-dist', d.dd_dist_chart);
    renderChart('risk-chart-ret-dist', d.return_dist_chart);
    renderChart('risk-chart-rolling-sharpe', d.rolling_sharpe_chart);
    document.getElementById('risk-table').innerHTML = buildTable(d.risk_metrics, [
      {key:'metric',label:'指标'},{key:'value',label:'值'}
    ]);
  }).catch(error => alert(error.message));
}

function loadLive() {
  let sid = document.getElementById('live-strategy').value;
  fetch('/api/live?strategy='+sid).then(readChartResponse).then(d => {
    let m = d.metrics;
    document.getElementById('live-metrics').innerHTML =
      metricCard('当前权益', '$'+m.final_capital, m.total_return_pct>=0?'positive':'negative') +
      metricCard('总收益率', m.total_return_pct+'%', m.total_return_pct>=0?'positive':'negative') +
      metricCard('夏普比率', m.sharpe_ratio, m.sharpe_ratio>1?'positive':'neutral') +
      metricCard('总交易', m.total_trades, 'neutral');
    renderChart('live-chart-price', d.price_chart);
    document.getElementById('live-trades-table').innerHTML = buildTable(d.trades, [
      {key:'id',label:'序号'},{key:'side',label:'方向'},{key:'entry_price',label:'入场价'},
      {key:'exit_price',label:'出场价'},{key:'pnl',label:'盈亏',color:'pnl'},{key:'pnl_pct',label:'收益率',color:'pnl'}
    ]);
    let rc = d.risk_config;
    document.getElementById('live-risk-metrics').innerHTML =
      metricCard('最大仓位', rc.max_position_size_pct, 'neutral') +
      metricCard('止损线', '-'+rc.stop_loss_pct, 'negative') +
      metricCard('最大回撤限制', '-'+rc.max_drawdown_pct, 'negative') +
      metricCard('日损失限制', '-'+rc.max_daily_loss_pct, 'negative');
  }).catch(error => alert(error.message));
}

let _editingConfigId = null;

function toggleLeverageFields() {
  const isSwap = document.getElementById('ex-market-type').value === 'swap';
  document.querySelectorAll('.ex-derivative-field').forEach(el => {
    el.style.display = isSwap ? 'block' : 'none';
  });
}

function showAddExchange() {
  _editingConfigId = null;
  document.getElementById('exchange-form-title').textContent = '添加交易所';
  document.getElementById('ex-config-id').value = '';
  document.getElementById('ex-config-id').disabled = false;
  document.getElementById('ex-api-key').value = '';
  document.getElementById('ex-secret').value = '';
  document.getElementById('ex-password').value = '';
  document.getElementById('ex-sandbox').value = 'true';
  document.getElementById('ex-market-type').value = 'spot';
  document.getElementById('ex-leverage').value = '1';
  document.getElementById('ex-margin-mode').value = 'cross';
  document.getElementById('ex-position-mode').value = 'net';
  document.getElementById('ex-order-type').value = 'market';
  document.getElementById('ex-rate-limit').value = '1000';
  document.getElementById('ex-test-result').innerHTML = '';
  document.getElementById('exchange-form').style.display = 'block';
  toggleLeverageFields();
  loadExchangeOptions();
}

function hideExchangeForm() {
  document.getElementById('exchange-form').style.display = 'none';
  _editingConfigId = null;
}

function loadExchangeOptions() {
  tradeFetch('/api/exchanges/supported').then(r=>r.json()).then(d => {
    let sel = document.getElementById('ex-exchange-id');
    sel.innerHTML = '';
    d.sort((a, b) => (b.id === 'okx') - (a.id === 'okx') || a.name.localeCompare(b.name));
    d.forEach(e => {
      let opt = document.createElement('option');
      opt.value = e.id;
      opt.textContent = e.name + (e.has_sandbox ? ' (支持沙箱)' : '');
      sel.appendChild(opt);
    });
    if (d.some(e => e.id === 'okx')) sel.value = 'okx';
    sel.onchange = function() {
      document.getElementById('ex-password-group').style.display = this.value === 'okx' ? 'flex' : 'none';
    };
    document.getElementById('ex-password-group').style.display = sel.value === 'okx' ? 'flex' : 'none';
  });
}

function loadExchanges() {
  tradeFetch('/api/exchanges').then(r=>r.json()).then(d => {
    let html = '';
    d.forEach(ex => {
      let badge = ex.sandbox ? '<span class="badge badge-sandbox">沙箱</span>' : '<span class="badge badge-live">实盘</span>';
      html += '<div class="exchange-card"><div class="exchange-info">' +
        '<h3>' + ex.name + ' ' + badge + '</h3>' +
        '<p>交易所: ' + ex.exchange_id + ' | 市场: ' + ex.market_type + '</p>' +
        '<p>杠杆: ' + (ex.leverage || 1) + 'x | 保证金: ' + (ex.margin_mode || 'cross') +
        ' | 持仓: ' + (ex.position_mode || 'net') + ' | 下单: ' + (ex.default_order_type || 'market') + '</p>' +
        '<p>API Key: ' + (ex.has_api_key ? '✅ 已配置' : '❌ 未配置') +
        ' | Secret: ' + (ex.has_secret ? '✅ 已配置' : '❌ 未配置') + '</p>' +
        '<p>更新: ' + (ex.updated_at || '-') + '</p>' +
        '</div><div class="exchange-actions">' +
        '<button class="btn-sm btn-test" onclick="testConn(\'' + ex.id + '\')">🔌 测试</button>' +
        '<button class="btn-sm btn-edit" onclick="editExchange(\'' + ex.id + '\')">✏️ 编辑</button>' +
        '<button class="btn-sm btn-del" onclick="delExchange(\'' + ex.id + '\')">🗑️ 删除</button>' +
        '</div></div>';
    });
    if (!d.length) html = '<p style="color:#8888aa">暂无交易所配置，点击上方按钮添加</p>';
    document.getElementById('exchange-list').innerHTML = html;
  });
}

function saveExchange() {
  let data = {
    name: document.getElementById('ex-config-id').value || document.getElementById('ex-exchange-id').value,
    exchange_id: document.getElementById('ex-exchange-id').value,
    api_key: document.getElementById('ex-api-key').value,
    secret: document.getElementById('ex-secret').value,
    password: document.getElementById('ex-password').value,
    market_type: document.getElementById('ex-market-type').value,
    leverage: +document.getElementById('ex-leverage').value,
    margin_mode: document.getElementById('ex-margin-mode').value,
    position_mode: document.getElementById('ex-position-mode').value,
    default_order_type: document.getElementById('ex-order-type').value,
    sandbox: document.getElementById('ex-sandbox').value === 'true',
    rate_limit: +document.getElementById('ex-rate-limit').value,
  };
  if (data.market_type === 'swap' && (!Number.isInteger(data.leverage) || data.leverage < 1 || data.leverage > 125)) {
    document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-error">❌ 杠杆倍数必须是 1 到 125 之间的整数</div>';
    return;
  }
  let configId = _editingConfigId || document.getElementById('ex-config-id').value;
  if (!configId) { alert('请填写配置名称'); return; }
  const isNew = !_editingConfigId;
  if (isNew) {
    data.id = configId;
    tradeFetch('/api/exchanges', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
    }).then(r=>r.json()).then(d => {
      if (d.success) {
        document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-success">✅ 配置已保存</div>';
        hideExchangeForm();
        loadExchanges();
      } else {
        document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-error">❌ ' + (d.error || '保存失败') + '</div>';
      }
    });
    return;
  }
  tradeFetch('/api/exchanges/' + encodeURIComponent(configId), {
    method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  }).then(r=>r.json()).then(d => {
    if (d.success) {
      document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-success">✅ 配置已保存</div>';
      hideExchangeForm();
      loadExchanges();
    } else {
      document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-error">❌ ' + (d.error || '保存失败') + '</div>';
    }
  });
}

function editExchange(configId) {
  tradeFetch('/api/exchanges/' + encodeURIComponent(configId)).then(r=>r.json()).then(d => {
    _editingConfigId = configId;
    document.getElementById('exchange-form-title').textContent = '编辑交易所: ' + configId;
    document.getElementById('ex-config-id').value = configId;
    document.getElementById('ex-config-id').disabled = true;
    document.getElementById('ex-api-key').value = '';
    document.getElementById('ex-secret').value = '';
    document.getElementById('ex-password').value = '';
    document.getElementById('ex-api-key').placeholder = d.has_api_key ? '已配置（留空保持不变）' : '输入API Key';
    document.getElementById('ex-secret').placeholder = d.has_secret ? '已配置（留空保持不变）' : '输入Secret';
    document.getElementById('ex-password').placeholder = d.has_password ? '已配置（留空保持不变）' : '输入Passphrase';
    document.getElementById('ex-market-type').value = d.market_type || 'spot';
    document.getElementById('ex-leverage').value = d.leverage || 1;
    document.getElementById('ex-margin-mode').value = d.margin_mode || 'cross';
    document.getElementById('ex-position-mode').value = d.position_mode || 'net';
    document.getElementById('ex-order-type').value = d.default_order_type || 'market';
    document.getElementById('ex-sandbox').value = d.sandbox ? 'true' : 'false';
    document.getElementById('ex-rate-limit').value = d.rate_limit || 1000;
    document.getElementById('ex-test-result').innerHTML = '';
    document.getElementById('exchange-form').style.display = 'block';
    toggleLeverageFields();
    loadExchangeOptions();
    setTimeout(() => {
      document.getElementById('ex-exchange-id').value = d.exchange_id || 'okx';
      document.getElementById('ex-password-group').style.display = d.exchange_id === 'okx' ? 'flex' : 'none';
    }, 500);
  });
}

function delExchange(configId) {
  if (!confirm('确定删除配置 "' + configId + '"？')) return;
  tradeFetch('/api/exchanges/' + encodeURIComponent(configId), {method:'DELETE'}).then(r=>r.json()).then(d => {
    if (d.success) loadExchanges();
    else alert('删除失败: ' + d.error);
  });
}

function testConn(configId) {
  tradeFetch('/api/exchanges/' + encodeURIComponent(configId) + '/test').then(r=>r.json()).then(d => {
    if (d.success) alert('✅ ' + d.message);
    else alert('❌ 连接失败: ' + d.error);
  });
}

function testConnection() {
  let configId = _editingConfigId || document.getElementById('ex-config-id').value;
  if (!configId) { alert('请先填写配置名称并保存'); return; }
  document.getElementById('ex-test-result').innerHTML = '<div class="alert" style="color:#ffa502">⏳ 测试连接中...</div>';
  saveExchange();
  setTimeout(() => {
    tradeFetch('/api/exchanges/' + encodeURIComponent(configId) + '/test').then(r=>r.json()).then(d => {
      if (d.success) {
        document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-success">✅ ' + d.message + (d.usdt_balance !== undefined ? '<br>USDT余额: ' + d.usdt_balance : '') + '</div>';
      } else {
        document.getElementById('ex-test-result').innerHTML = '<div class="alert alert-error">❌ 连接失败: ' + d.error + '</div>';
      }
    });
  }, 500);
}

function loadSandboxConfigs() {
  tradeFetch('/api/exchanges').then(r=>r.json()).then(d => {
    let sel = document.getElementById('sb-config');
    sel.innerHTML = '';
    const configs = d.filter(ex => ex.sandbox === true);
    if (!configs.length) sel.add(new Option('请先添加沙箱配置', ''));
    configs.forEach(ex => {
      let opt = document.createElement('option');
      opt.value = ex.id;
      opt.textContent = ex.name + ' (' + ex.exchange_id + ')' + ' [沙箱]';
      sel.appendChild(opt);
    });
  });
}

function loadSandbox() {
  let configId = document.getElementById('sb-config').value;
  if (!configId) { alert('请先选择交易所配置'); return; }
  tradeFetch('/api/sandbox/balance?config_id=' + encodeURIComponent(configId)).then(r=>r.json()).then(d => {
    if (d.error) {
      document.getElementById('sb-balance').innerHTML = '<div class="alert alert-error">❌ ' + d.error + '</div>';
      return;
    }
    document.getElementById('sandbox-warning').style.display = d.sandbox ? 'block' : 'none';
    let balHtml = '';
    d.balances.forEach(b => {
      if (b.total > 0) balHtml += metricCard(b.currency, '可用: ' + b.free.toFixed(4) + ' | 总计: ' + b.total.toFixed(4), 'neutral');
    });
    if (!balHtml) balHtml = '<p style="color:#8888aa">无余额</p>';
    document.getElementById('sb-balance').innerHTML = balHtml;
    loadSandboxOrders();
    loadSandboxPositions();
  });
}

function placeOrder() {
  let configId = document.getElementById('sb-config').value;
  if (!configId) { alert('请先选择交易所配置'); return; }
  let side = document.getElementById('sb-side').value;
  let data = {
    config_id: configId,
    symbol: document.getElementById('sb-symbol').value,
    side: side,
    type: document.getElementById('sb-type').value,
    amount: +document.getElementById('sb-amount').value,
    price: document.getElementById('sb-type').value === 'limit' ? +document.getElementById('sb-price').value : undefined,
  };
  tradeFetch('/api/sandbox/order', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  }).then(r=>r.json()).then(d => {
    if (d.success) {
      document.getElementById('sb-order-result').innerHTML = '<div class="alert alert-success">✅ 订单已提交: ' + d.order_id + '</div>';
      setTimeout(() => { loadSandbox(); loadSandboxOrders(); }, 1000);
    } else {
      document.getElementById('sb-order-result').innerHTML = '<div class="alert alert-error">❌ ' + d.error + '</div>';
    }
  });
}

function loadSandboxOrders() {
  let configId = document.getElementById('sb-config').value;
  if (!configId) return;
  tradeFetch('/api/sandbox/orders?config_id=' + encodeURIComponent(configId) + '&symbol=' + document.getElementById('sb-symbol').value)
    .then(r=>r.json()).then(d => {
      if (d.orders && d.orders.length) {
        document.getElementById('sb-open-orders').innerHTML = buildTable(d.orders, [
          {key:'id',label:'订单ID'},{key:'symbol',label:'交易对'},{key:'side',label:'方向'},
          {key:'type',label:'类型'},{key:'price',label:'价格'},{key:'amount',label:'数量'},
          {key:'filled',label:'已成交'},{key:'status',label:'状态'}
        ]) + '<div class="controls" style="margin-top:8px"><button class="btn btn-sm btn-del" onclick="cancelAllOrders()">取消所有挂单</button></div>';
      } else {
        document.getElementById('sb-open-orders').innerHTML = '<p style="color:#8888aa">暂无挂单</p>';
      }
    });
}

function cancelAllOrders() {
  let configId = document.getElementById('sb-config').value;
  let symbol = document.getElementById('sb-symbol').value;
  tradeFetch('/api/sandbox/orders/cancel', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({config_id: configId, symbol: symbol})
  }).then(r=>r.json()).then(d => {
    if (d.success) { alert('✅ 已取消 ' + d.canceled + ' 个挂单'); loadSandboxOrders(); }
    else alert('❌ ' + d.error);
  });
}

function loadSandboxPositions() {
  let configId = document.getElementById('sb-config').value;
  if (!configId) return;
  tradeFetch('/api/sandbox/positions?config_id=' + encodeURIComponent(configId))
    .then(r=>r.json()).then(d => {
      if (d.positions && d.positions.length) {
        document.getElementById('sb-positions').innerHTML = buildTable(d.positions, [
          {key:'symbol',label:'交易对'},{key:'side',label:'方向'},{key:'size',label:'数量'},
          {key:'entry_price',label:'入场价'},{key:'mark_price',label:'标记价'},
          {key:'unrealized_pnl',label:'未实现盈亏',color:'pnl'},{key:'leverage',label:'杠杆'}
        ]);
      } else {
        document.getElementById('sb-positions').innerHTML = '<p style="color:#8888aa">暂无持仓（现货模式无持仓概念）</p>';
      }
    });
}

loadOverview();
</script>
</body>
</html>
"""


@bp.get("/api/assets/plotly.min.js")
def plotly_script():
    return send_file(Path(plotly.__file__).parent / "package_data" / "plotly.min.js")


@bp.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

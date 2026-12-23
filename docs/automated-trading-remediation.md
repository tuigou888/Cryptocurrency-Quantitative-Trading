# 自动化频繁交易缺陷修复跟踪

> 来源：对当前量化交易系统“能否支持真实自动化频繁交易”的代码审查结论。
> 状态图例：`[ ] 待修复` / `[~] 修复中` / `[x] 已修复` / `[!] 暂缓（需架构升级）`
> 每次修复完成后同步更新本表与对应章节的“修复记录”。

## 一、总体判断

当前系统可以发起真实下单，但定位仍是“低频、单策略、单币种、人工值守的自动化交易原型”。
本轮已针对订单幂等、成交跟踪、持仓对账、并发安全、实时风控与行情新鲜度完成 P0 级修复；
多引擎/多交易对、WebSocket 事件驱动与订单簿智能执行仍属于后续架构升级项。

## 二、缺陷总览

| 编号 | 级别 | 问题 | 状态 | 主要位置 |
|------|------|------|------|----------|
| P0-1 | 严重 | `create_order` 盲目重试可能导致重复下单；缺少客户端订单号幂等 | [x] | `exchange/ccxt_connector.py`、`execution/order_manager.py` |
| P0-2 | 严重 | 订单成交状态无持续跟踪；持仓与交易所失同步；同步失败后永不重试 | [x] | `execution/order_manager.py`、`core/engine.py` |
| P0-3 | 严重 | 对冲模式 `positionSide` 平仓方向写反；缺少 `reduceOnly` | [x] | `execution/order_manager.py` |
| P0-4 | 严重 | 止损止盈附加单不区分市场；交易所侧触发后本地状态不同步 | [x] | `execution/order_manager.py`、`core/engine.py` |
| P0-5 | 严重 | 风控参数未接入引擎；权益/敞口刷新过慢；缺少频率限制与紧急停机 | [x] | `core/engine.py`、`risk/manager.py` |
| P0-6 | 严重 | tick/组合刷新/停止无锁并发；调度未对齐 K 线收盘且可能重叠 | [x] | `core/engine.py` |
| P0-7 | 严重 | 启动/重启无交易所对账；订单事件与本地记录可能丢失 | [x] | `core/engine.py`、`data/storage.py` |
| P0-8 | 严重 | 行情失败回退陈旧缓存；未校验 K 线新鲜度；使用私有连接拉公共行情 | [x] | `data/manager.py`、`core/engine.py` |
| P1-1 | 高 | 调度未对齐 K 线收盘、使用未收盘 K 线、同一根 K 线重复触发信号 | [x] | `core/engine.py` |
| P1-2 | 高 | 回测与实盘执行/风控模型不一致（网格全平、无止损止盈等） | [x] | `backtest/engine.py` |
| P1-3 | 中 | 仅单引擎、单交易对、只做多，无事件驱动/WebSocket | [!] | 架构级，需独立交易服务 |
| P1-4 | 中 | 基于订单簿的限价/改单/撤单、滑点保护、部分成交管理 | [~] | `execution/order_manager.py`（部分覆盖） |
| P1-5 | 中 | Web UI 仅允许沙盒，实盘引擎与页面状态隔离 | [!] | 产品/安全策略，需单独设计 |

---

## 三、逐项详情与修复记录

### P0-1 下单幂等与重试语义

**问题**
- `CcxtConnector.create_order` 通过 `_with_retry` 对 `NetworkError`/`RequestTimeout`/`ExchangeError` 重试。
- 交易所已接收订单但响应超时时，重试会重复下单；`ExchangeError` 还包含大量不可重试的业务错误。
- 未使用客户端订单号（`clOrdId`）作为幂等键。

**修复方案**
- `create_order` 只提交一次，不再对歧义错误盲目重试。
- 自动生成符合交易所规则的 `clientOrderId`（`clOrdId`），并随订单返回、持久化。
- 提交超时后按 `clientOrderId` 查询确认：查到则视为成功，查不到则抛出“状态未知需对账”的错误。
- 收窄读接口重试范围，不再重试通用 `ExchangeError`。

**验收**
- 模拟 `RequestTimeout`：只调用一次交易所下单，随后按客户端订单号查询并返回已有订单。
- 查询也失败时抛出明确异常，不产生第二笔订单。

**修复记录**
- [x] 已修复（2026-12-23）
  - `exchange/ccxt_connector.py`：新增 `_generate_client_order_id()`、`get_order_by_client_id()`、`_reconcile_uncertain_order()`；`create_order` 改为单次提交 + 客户端订单号对账；`RETRYABLE_EXCEPTIONS` 移除 `ExchangeError`。
  - `exchange/errors.py`：新增 `OrderPlacementUncertain` 异常，携带 `client_order_id`。
  - `exchange/base.py`：`Order` 增加 `client_order_id` 字段。
  - `execution/order_manager.py`：捕获 `OrderPlacementUncertain` 并记入 `_uncertain_orders`，供后续 tick 对账。
  - 测试：`TestOrderIdempotency`（4 项）通过。

---

### P0-2 订单成交跟踪与持仓同步

**问题**
- 仅 `FILLED` 才更新引擎持仓；`OPEN`/`PARTIALLY_FILLED` 订单无后续轮询。
- `sync_open_orders()` 定义后从未被调用。
- `_sync_position_from_exchange()` 首次失败后 `_position_synced=True` 不再重试。

**修复方案**
- `OrderManager` 维护本地挂单并支持按订单号刷新；引擎每轮 tick 同步挂单状态，按增量成交更新持仓与数据库状态。
- 挂单进入终态（filled/canceled/rejected/expired）后移出跟踪集合。
- 持仓同步仅在成功后置位；衍生品账户在交易所已无持仓时以交易所为准重置本地状态。
- 新增 5 秒间隔的挂单轮询任务，限价单成交不必等到下一根 K 线。
- 启动对账时把交易所已有挂单纳入成交跟踪。

**验收**
- 限价单先返回 `open`，后续 tick 返回 `filled`，引擎持仓最终正确且只入账一次。
- 首次持仓同步抛异常，下一次 tick 会重试并成功同步。

**修复记录**
- [x] 已修复（2026-12-23）
  - `execution/order_manager.py`：新增 `TrackedOrder`、`refresh_tracked_orders()`、`reconcile_uncertain_orders()`、`has_pending_orders()`；`sync_open_orders()` 将交易所挂单纳入跟踪；挂单增量成交按 `accounted_units` 去重。
  - `core/engine.py`：新增 `_process_pending_orders()`、`_apply_tracked_fill()`、`_apply_buy_fill()`、`_apply_sell_fill()`；`_poll_orders()` 5 秒轮询；`_sync_position_from_exchange()` 失败不置位、成功才置位，并忽略 stale 快照；交易所持仓消失时清理本地状态。
  - `data/storage.py`：新增 `update_trade_status()`。
  - 测试：`TestTrackedOrderFills`（2 项）、`TestReconciliation`（5 项）通过。

---

### P0-3 对冲模式平仓参数

**问题**
- `positionSide = "long" if order_side == BUY else "short"` 在平多（SELL）时传成 `short`，变成开空。
- 平仓单没有 `reduceOnly`，可能反向开仓。

**修复方案**
- 根据“开/平 + 买卖方向”推导 hedge 模式的 `positionSide`：
  - 开多 BUY→long；平多 SELL→long；开空 SELL→short；平空 BUY→short。
- 衍生品净持仓模式平仓信号附加 `reduceOnly=True`；hedge 模式通过 `positionSide` 表达减仓（OKX 不接受 hedge 模式 `reduceOnly`）。

**验收**
- hedge 模式平多：`SELL + positionSide=long`。
- 净持仓模式平多：`SELL + reduceOnly=True` 且不带 `positionSide`。

**修复记录**
- [x] 已修复（2026-12-23）
  - `execution/order_manager.py`：新增 `_build_order_params()`、`_is_closing_signal()`；`Signal` 增加 `reduce_only`/`position_side`。
  - `core/engine.py`：`_apply_close_amount()` 为平仓信号标记 `reduce_only=True` 与 `position_side`。
  - 测试：`TestOrderParams` 中 hedge/net 平仓参数用例通过。

---

### P0-4 止损止盈附加单

**问题**
- 现货订单也传 `stopLoss`/`takeProfit`，OKX 现货可能拒绝。
- 交易所侧止损/止盈触发后引擎状态不同步。

**修复方案**
- 仅衍生品订单附加交易所侧 `stopLoss`/`takeProfit`；现货依赖引擎侧轮询风控并在文档说明。
- 引擎每轮持仓同步发现交易所持仓已消失时，以交易所为准清理本地持仓状态（覆盖交易所侧止盈止损/手动平仓）。
- 止损止盈价格在成交后使用实际成交价重算/记录（本地风控以实际入场价计算）。

**验收**
- 现货订单参数不包含 `stopLoss`/`takeProfit`。
- 永续订单仍包含附加止盈止损；交易所持仓消失后引擎本地持仓归零。

**修复记录**
- [x] 已修复（2026-12-23）
  - `execution/order_manager.py`：`_build_order_params()` 仅在衍生品分支附加 `stopLoss`/`takeProfit`。
  - `core/engine.py`：`_sync_position_from_exchange()` 检测到衍生品交易所持仓为空时调用 `_clear_position_state()`。
  - 测试：`test_spot_order_has_no_exchange_side_stop_loss`、`test_derivative_order_attaches_stop_loss_and_take_profit`、`test_stale_portfolio_snapshot_does_not_clear_position` 通过。

---

### P0-5 风控接入与频率限制

**问题**
- 引擎只把 `leverage` 传给 `RiskManager`，未读取 `settings.risk`。
- 权益/敞口 5 分钟刷新一次；无下单频率限制、冷却期与紧急停机。

**修复方案**
- 引擎从 `settings.risk` 读取并合并风控配置（同时保留传入覆盖）。
- `RiskManager` 增加：每分钟最大下单次数、下单冷却时间、紧急停机开关、单笔价格偏离校验。
- 下单前刷新账户权益/敞口（非 dry-run），权益/敞口定时刷新改为 1 分钟。
- 暴露停机/恢复方法，风控拒绝时写入审计日志。

**验收**
- 自定义风控配置能覆盖默认值；超过每分钟下单次数或冷却期内下单被拒绝。
- 紧急停机后所有开仓信号被拒绝，恢复后可正常交易。

**修复记录**
- [x] 已修复（2026-12-23）
  - `core/engine.py`：构造 `RiskManager` 时合并 `settings.risk` 的 `RISK_CONFIG_KEYS`；组合刷新改为 1 分钟；新增 `set_emergency_stop()`、`emergency_stop()`；风控拒绝时发布 ERROR 事件。
  - `risk/manager.py`：新增 `max_orders_per_minute`、`order_cooldown_seconds`、`max_price_deviation_pct`、`emergency_stop`、`reference_price`、`record_order()`、`_check_order_frequency()`；紧急停机只拦开仓、允许平仓。
  - 测试：`TestRiskFrequencyAndEmergency`（6 项）通过。

---

### P0-6 并发锁与调度安全

**问题**
- tick、组合刷新、停止操作并发读写共享状态无锁。
- APScheduler 定时任务未设置 `max_instances`/`coalesce`，慢请求会重叠执行。

**修复方案**
- `TradingEngine` 增加 `RLock`，保护 tick、组合刷新、信号执行、持仓同步与状态读写。
- 调度任务设置 `max_instances=1`、`coalesce=True`、`misfire_grace_time`。
- 停止流程在锁内切换状态，避免与 tick 竞态。

**验收**
- 并发调用 tick 与组合刷新不产生异常或重复下单；调度任务不会重叠。

**修复记录**
- [x] 已修复（2026-12-23）
  - `core/engine.py`：新增 `self._lock = threading.RLock()`；`_on_tick()`、`_update_portfolio()`、`_execute_signal()`、`_poll_orders()` 均在锁内执行；所有调度任务增加 `max_instances=1`、`coalesce=True`。
  - 测试：`TestEngineConcurrency`（2 项）通过。

---

### P0-7 启动/重启对账与状态持久化

**问题**
- 启动时不读取 `engine_state.json`，不与交易所挂单/持仓对账。
- 订单状态变化不落库；写库失败仅告警。

**修复方案**
- 启动时执行对账：同步交易所持仓、拉取当前挂单并纳入跟踪、回填入场元数据。
- 每次订单状态变化更新数据库（状态/成交量/成交价/手续费）。
- 运行期间定期持久化引擎状态（含最后处理 K 线），关机时保存。

**验收**
- 重启后能接管交易所已有挂单与持仓；订单从 open 变 filled 后数据库状态更新。

**修复记录**
- [x] 已修复（2026-12-23）
  - `core/engine.py`：新增 `_reconcile_with_exchange()`、`_persist_state()`、`_load_persisted_state()`；启动时调用对账；每分钟持久化状态；关机时复用 `_persist_state()`。
  - `execution/order_manager.py`：`sync_open_orders()` 将交易所挂单纳入 `_tracked_orders`；`_persist_order_update()` 写入终态。
  - `data/storage.py`：新增 `update_trade_status()`。
  - 测试：`TestReconciliation` 相关用例通过。

---

### P0-8 行情新鲜度与数据源

**问题**
- `get_latest_candles` 异常时回退本地缓存，可能用过期价格交易。
- 未校验最后一根 K 线时间；使用带私有凭证的连接器拉公共行情。

**修复方案**
- `get_latest_candles` 默认不回退陈旧缓存（可显式开启），失败返回空数据。
- 引擎校验 K 线新鲜度：丢弃未收盘 K 线；最后一根已收盘 K 线过旧时拒绝交易并报错。
- 实时行情优先使用公共连接器，避免私有凭证/权限影响行情获取。

**验收**
- 交易所行情失败时引擎不使用旧缓存下单。
- 过期 K 线触发错误状态；未收盘 K 线不参与信号计算。

**修复记录**
- [x] 已修复（2026-12-23）
  - `data/manager.py`：新增 `_create_market_connector()` 优先公共连接器；`get_latest_candles(..., allow_stale_fallback=False)` 默认不回退缓存。
  - `core/engine.py`：新增 `_closed_candles()`、`_candles_stale()`、`_index_epoch_ms()`（修复 pandas 无时区时间戳按 UTC 换算导致的本地时区偏移）；过期或未收盘数据拒绝交易。
  - 测试：`TestMarketDataFreshness`（5 项）通过。

---

### P1-1 调度对齐与已收盘 K 线

**问题**
- interval 调度未对齐 K 线收盘；每次用未收盘 K 线计算信号；同一根 K 线可重复触发。

**修复方案**
- 按“下一个 K 线收盘时间 + 缓冲”动态调度下一次 tick。
- 仅使用已收盘 K 线计算信号；记录最后处理的 K 线时间戳，同一根 K 线只处理一次信号。

**验收**
- 下一次 tick 时间对齐 K 线收盘；同一根 K 线不会重复下单。

**修复记录**
- [x] 已修复（2026-12-23）
  - `core/engine.py`：新增 `_schedule_next_tick()`、`_tick_and_reschedule()`；`_on_tick()` 使用 `_last_bar_time` 去重；`_closed_candles()` 丢弃未收盘 K 线。
  - 测试：`test_tick_skips_same_closed_candle`、`test_closed_candles_drops_forming_candle` 通过。

---

### P1-2 回测与实盘一致性

**问题**
- 回测无止损止盈/风控/杠杆，网格策略回测全平与实盘部分卖不一致。

**修复方案**
- 回测引擎支持按 `Signal.amount` 部分平仓；支持配置 `stop_loss_pct`/`take_profit_pct` 并在每根 K 线检查；默认读取 `settings.risk` 的止损止盈比例。

**验收**
- 部分卖出信号只平掉指定数量；止损触发后按止损价附近平仓并记录交易。

**修复记录**
- [x] 已修复（2026-12-23）
  - `backtest/engine.py`：`BacktestEngine` 新增 `stop_loss_pct`/`take_profit_pct` 参数；`_close_position()` 支持部分平仓与手续费分摊；`_check_risk_exit()` 每根 K 线检查止损止盈；`_process_signal()` 按 `signal.amount` 限制买入/卖出数量。
  - 测试：`TestBacktestConsistency`（2 项）通过。

---

### P1-3 多引擎/多交易对/事件驱动

**问题**
- 单引擎单交易对、无 WebSocket、无做空路径。

**修复方案**
- 架构级改造：独立交易服务、多实例调度、`ccxt.pro` 行情/订单推送、完整多空持仓模型。本轮不实施，列为后续路线。

**修复记录**
- 暂缓（架构升级项）

---

### P1-4 订单簿执行与部分成交管理

**问题**
- 市价单为主，缺少订单簿滑点保护、改单/撤单、部分成交处理。

**修复方案**
- 本轮已通过 P0-2 补齐部分成交跟踪与终态清理；订单簿执行与智能路由留待后续。

**修复记录**
- 部分修复（部分成交跟踪随 P0-2 完成）

---

### P1-5 Web UI 实盘控制隔离

**问题**
- Web 控制器只允许沙盒配置，实盘 CLI 引擎与页面状态隔离。

**修复方案**
- 安全策略保持现状；实盘可视化控制需单独设计权限与二次确认后实施。

**修复记录**
- 暂缓（安全策略项）

---

## 四、验证记录

| 日期 | 范围 | 结果 |
|------|------|------|
| 2026-12-23 | 基线全量 pytest | 204 passed |
| 2026-12-23 | 新增 `tests/test_frequent_trading_fixes.py` 回归测试 | 32 passed |
| 2026-12-23 | 全量 `tests/` + `crypto_quant/tests/` | 256 passed |

## 五、后续建议

1. 多引擎/多交易对需要独立交易服务与仓位管理模型，当前单引擎结构不应直接并行多实例。
2. 实盘频繁交易建议接入 `ccxt.pro` WebSocket（ticker/K 线/订单/持仓推送），替代轮询。
3. Web UI 实盘控制需增加权限、二次确认和风控状态展示后再放开。
4. 建议在模拟盘持续运行观察订单生命周期、止损止盈与对账日志，确认无异常后再评估实盘。

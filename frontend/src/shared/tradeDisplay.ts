/**
 * Human-readable labels for persisted trade records.
 *
 * `status` comes from the exchange adapter ("filled", "open", ...), except for
 * local dry-run fills which are recorded as "simulated". `mode` distinguishes
 * local simulation, sandbox and live trading.
 */

export type TradeMode = 'dry_run' | 'sandbox' | 'live' | string | null | undefined

const MODE_LABELS: Record<string, string> = {
  dry_run: '模拟成交',
  sandbox: '模拟盘',
  live: '实盘',
};

const STATUS_LABELS: Record<string, string> = {
  simulated: '模拟成交',
  filled: '已成交',
  closed: '已成交',
  open: '挂单中',
  pending: '等待中',
  partially_filled: '部分成交',
  canceled: '已撤销',
  rejected: '已拒绝',
  expired: '已过期',
  unknown: '未知',
};

export function tradeModeLabel(mode: TradeMode): string {
  if (!mode) return '未知';
  return MODE_LABELS[mode] ?? mode;
}

export function tradeStatusLabel(status: string | null | undefined): string {
  if (!status) return '未知';
  return STATUS_LABELS[status] ?? status;
}

export function tradeStatusClass(status: string | null | undefined): string {
  const value = (status || '').toLowerCase();
  if (value === 'simulated') return 'badge-sandbox';
  if (value === 'filled' || value === 'closed') return 'badge-running';
  if (value === 'open' || value === 'pending' || value === 'partially_filled') {
    return 'badge-pending';
  }
  if (value === 'canceled' || value === 'rejected' || value === 'expired') {
    return 'badge-stopped';
  }
  return 'badge-neutral';
}

export function executionModeLabel(
  dryRun: boolean | null | undefined,
  sandbox?: boolean | null,
): string {
  if (dryRun == null) return '-';
  if (dryRun) return '本地模拟成交';
  return sandbox === false ? '实盘真实下单' : '模拟盘真实下单';
}

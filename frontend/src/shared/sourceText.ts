import type { DataSourceMeta } from './types';

export function formatSourceText(
  source?: DataSourceMeta | null,
  includeSimulatedNote = false,
): string {
  if (!source) return '';
  if (source.type === 'account') {
    const parts = [`${source.exchange_name || 'OKX'} 实际账户`];
    if (source.config_name) parts.push(source.config_name);
    if (source.snapshots) parts.push(`${source.snapshots} 个权益快照`);
    if (source.fetched_at) {
      parts.push(`读取于 ${source.fetched_at.slice(0, 19).replace('T', ' ')}`);
    }
    return parts.join(' · ');
  }

  const parts: string[] = [];
  if (source.exchange_name) parts.push(`${source.exchange_name} 公共历史行情 API`);
  if (source.symbol) parts.push(source.symbol);
  if (source.timeframe) parts.push(source.timeframe);
  if (source.bars) parts.push(`${source.bars} 根 K 线`);
  if (source.start && source.end) {
    parts.push(
      `${source.start.slice(0, 16).replace('T', ' ')} ~ ${source.end.slice(0, 16).replace('T', ' ')}`,
    );
  }
  if (includeSimulatedNote) parts.push('回测为模拟撮合');
  return parts.join(' · ');
}

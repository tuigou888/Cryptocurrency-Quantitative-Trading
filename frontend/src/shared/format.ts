export type SignTone = 'positive' | 'negative' | 'default';

export function signTone(
  value: number | null | undefined,
  zeroTone: SignTone = 'positive',
): SignTone {
  if (value == null) return 'default';
  if (value > 0) return 'positive';
  if (value < 0) return 'negative';
  return zeroTone;
}

export function signClass(value: number | null | undefined): string {
  if (value == null) return '';
  if (value > 0) return 'positive';
  if (value < 0) return 'negative';
  return '';
}

export function formatNumber(
  value: number | null | undefined,
  maxFractionDigits?: number,
): string {
  if (value == null) return '--';
  if (maxFractionDigits == null) return value.toLocaleString('en-US');
  return value.toLocaleString('en-US', { maximumFractionDigits: maxFractionDigits });
}

export function createNumberFormatter(
  maxFractionDigits?: number,
): (value: number | null | undefined) => string {
  return value => formatNumber(value, maxFractionDigits);
}

export function formatSignedMoney(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '-' : '';
  return `${sign}$${Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatPnl(value: number | null | undefined): string {
  if (value == null) return '--';
  return `${value >= 0 ? '+' : '-'}$${Math.abs(value).toFixed(2)}`;
}

export function formatSignedPercent(value: number): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

export function formatTime(value?: string | null): string {
  if (!value) return '-';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

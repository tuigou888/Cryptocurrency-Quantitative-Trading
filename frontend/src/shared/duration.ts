/**
 * Format the elapsed time since a position was opened.
 *
 * Returns null when ``openedAt`` is missing or unparseable so callers can
 * fall back to a placeholder instead of rendering a bogus duration.
 */
export function formatHoldingDuration(
  openedAt: string | null | undefined,
  now: number = Date.now(),
): string | null {
  if (!openedAt) return null;
  const opened = new Date(openedAt).getTime();
  if (Number.isNaN(opened)) return null;
  let seconds = Math.max(0, Math.floor((now - opened) / 1000));
  const days = Math.floor(seconds / 86400);
  seconds -= days * 86400;
  const hours = Math.floor(seconds / 3600);
  seconds -= hours * 3600;
  const minutes = Math.floor(seconds / 60);
  seconds -= minutes * 60;
  if (days > 0) return `${days}天 ${hours}小时 ${minutes}分`;
  if (hours > 0) return `${hours}小时 ${minutes}分 ${seconds}秒`;
  return `${minutes}分 ${seconds}秒`;
}

export function formatHoldingDurationShort(
  openedAt: string | null | undefined,
  now: number = Date.now(),
): string {
  return formatHoldingDuration(openedAt, now) ?? '--';
}

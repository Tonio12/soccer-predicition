import type { MatchStatus } from '@/src/types/football';

export function dateKeyInZone(isoUtc: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date(isoUtc));
  const year = parts.find((part) => part.type === 'year')?.value;
  const month = parts.find((part) => part.type === 'month')?.value;
  const day = parts.find((part) => part.type === 'day')?.value;
  return `${year}-${month}-${day}`;
}

export function todayKey(timeZone: string): string {
  return dateKeyInZone(new Date().toISOString(), timeZone);
}

export function formatKickoff(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(isoUtc));
}

export function formatKickoffDetail(isoUtc: string, timeZone: string): string {
  const date = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(new Date(isoUtc));
  const time = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(isoUtc));
  return `${date} · ${time}`;
}

export function formatTime(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(isoUtc));
}

export function formatLongDate(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(new Date(isoUtc));
}

export function formatDateHeading(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone,
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(new Date(isoUtc));
}

export function formatRelativeDayLabel(isoUtc: string, timeZone: string): string {
  const key = dateKeyInZone(isoUtc, timeZone);
  const today = todayKey(timeZone);
  if (key === today) return 'Today';
  const tomorrow = dateKeyInZone(new Date(Date.now() + 86400000).toISOString(), timeZone);
  if (key === tomorrow) return 'Tomorrow';
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  }).format(new Date(isoUtc));
}

export function formatTimezoneLabel(timeZone: string, at = new Date()): string {
  const city = timeZone === 'UTC' ? 'UTC' : (timeZone.split('/').pop() ?? timeZone).replaceAll('_', ' ');
  const offset =
    new Intl.DateTimeFormat('en-GB', {
      timeZone,
      timeZoneName: 'shortOffset',
    })
      .formatToParts(at)
      .find((part) => part.type === 'timeZoneName')?.value ?? '';
  const normalized =
    offset === 'GMT' || offset === 'UTC' || offset === 'GMT+0' || offset === 'UTC+0'
      ? 'UTC+0'
      : offset.replace(/^GMT/, 'UTC');
  return `${city} · ${normalized}`;
}

export function formatTimestamp(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone,
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(isoUtc));
}

export function formatPicksDate(isoUtc: string, timeZone: string): string {
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    weekday: 'short',
    day: 'numeric',
    month: 'numeric',
    year: 'numeric',
  }).formatToParts(new Date(isoUtc));
  const value = (type: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === type)?.value ?? '';
  const monthIndex = Math.max(0, Number(value('month')) - 1);
  return `${value('weekday')}, ${value('day')} ${months[monthIndex]} ${value('year')}`;
}

export function addDaysKey(key: string, days: number): string {
  const [year, month, day] = key.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + days, 12));
  return date.toISOString().slice(0, 10);
}

export function isoFromDateKey(key: string): string {
  return `${key}T12:00:00.000Z`;
}

export function formatDayMonth(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone,
    day: 'numeric',
    month: 'short',
  }).format(new Date(isoUtc));
}

export function formatWeekdayShort(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone,
    weekday: 'short',
  }).format(new Date(isoUtc));
}

export function formatCampaignRange(startKey: string, days: number, timeZone: string): string {
  const start = isoFromDateKey(startKey);
  const end = isoFromDateKey(addDaysKey(startKey, Math.max(days, 1) - 1));
  const startMonth = new Intl.DateTimeFormat('en-GB', { timeZone, month: 'short' }).format(new Date(start));
  const endMonth = new Intl.DateTimeFormat('en-GB', { timeZone, month: 'short' }).format(new Date(end));
  const startDay = new Intl.DateTimeFormat('en-GB', { timeZone, day: 'numeric' }).format(new Date(start));
  const endLabel = formatDayMonth(end, timeZone);
  if (startMonth === endMonth) return `${startDay} – ${endLabel}`;
  return `${formatDayMonth(start, timeZone)} – ${endLabel}`;
}

export function statusLabel(status: MatchStatus): string {
  if (status === 'live') return 'Live';
  if (status === 'finished') return 'Full time';
  if (status === 'postponed') return 'Postponed';
  if (status === 'cancelled') return 'Cancelled';
  return 'Scheduled';
}

/** Documented demo freshness: updatedAt older than 12 hours is stale. */
export const DEMO_FRESHNESS_MS = 12 * 60 * 60 * 1000;

export function isStale(updatedAt: string, now = Date.now()): boolean {
  return now - new Date(updatedAt).getTime() > DEMO_FRESHNESS_MS;
}

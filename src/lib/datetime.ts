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
  return new Intl.DateTimeFormat(undefined, {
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

export function formatTimestamp(isoUtc: string, timeZone: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(isoUtc));
}

export function addDaysKey(key: string, days: number): string {
  const [year, month, day] = key.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day + days, 12));
  return date.toISOString().slice(0, 10);
}

export function isoFromDateKey(key: string): string {
  return `${key}T12:00:00.000Z`;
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

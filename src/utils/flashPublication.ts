import type { RealtimeMessageRecord } from '../services/eventService';

const beijingClock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const beijingDate = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
});

export function flashBeijingDate(timestamp: number): string {
  return beijingDate.format(timestamp);
}

export function flashPublicationTime(message: RealtimeMessageRecord): number | null {
  if (message.topic !== '快讯') return null;
  for (const raw of [message.metadata?.source_time, message.metadata?.published_at]) {
    if (typeof raw !== 'string') continue;
    const value = raw.trim().replace(' ', 'T');
    const match = value.match(/^(\d{4}-\d{2}-\d{2})T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$/i);
    if (!match) continue;
    const calendarDay = new Date(`${match[1]}T00:00:00Z`);
    if (!Number.isFinite(+calendarDay) || calendarDay.toISOString().slice(0, 10) !== match[1]) continue;
    const timestamp = Date.parse(match[2] ? value : `${value}+08:00`);
    if (Number.isFinite(timestamp)) return timestamp;
  }
  return null;
}

export function latestFlashPublication(messages: readonly RealtimeMessageRecord[], now = Date.now()): number | null {
  let latest: number | null = null;
  for (const message of messages) {
    const published = flashPublicationTime(message);
    if (published !== null && published <= now && (latest === null || published > latest)) latest = published;
  }
  return latest;
}

export function formatFlashPublication(timestamp: number): string {
  return beijingClock.format(timestamp);
}

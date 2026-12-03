// The clinic runs on one fixed timezone, so every time the UI shows is clinic
// time regardless of where the browser is. Matches CLINIC_TZ on the backend.
export const CLINIC_TZ = import.meta.env.VITE_CLINIC_TZ || 'Asia/Kolkata';

export function formatDateTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return { date: '—', time: '—' };
  const date = new Intl.DateTimeFormat(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    timeZone: CLINIC_TZ,
  }).format(d);
  const time = new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: CLINIC_TZ,
  }).format(d);
  return { date, time };
}

// "2026-11-24" for "today" at the clinic (not in the browser's timezone).
export function todayInClinic() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: CLINIC_TZ }).format(new Date());
}

export function shiftDate(yyyyMmDd, days) {
  const d = new Date(`${yyyyMmDd}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export function hourLabel(h) {
  const suffix = h < 12 || h === 24 ? 'AM' : 'PM';
  return `${h % 12 || 12} ${suffix}`;
}

export const STATUS_LABEL = {
  pending: 'Pending review',
  accepted: 'Confirmed',
  rejected: 'Declined',
  cancelled: 'Cancelled',
};

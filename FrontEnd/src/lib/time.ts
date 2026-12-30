export const TUNIS_TIMEZONE = "Africa/Tunis";

function parseDateParts(dateStr: string): [number, number, number] {
  const [year, month, day] = dateStr.split("-").map((part) => parseInt(part, 10));
  return [year, month, day];
}

export function tunisDateString(date: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: TUNIS_TIMEZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

export function addDays(dateStr: string, days: number): string {
  const [year, month, day] = parseDateParts(dateStr);
  const utc = new Date(Date.UTC(year, month - 1, day, 12));
  utc.setUTCDate(utc.getUTCDate() + days);
  const y = utc.getUTCFullYear();
  const m = String(utc.getUTCMonth() + 1).padStart(2, "0");
  const d = String(utc.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function startOfWeek(dateStr: string): string {
  const [year, month, day] = parseDateParts(dateStr);
  const utc = new Date(Date.UTC(year, month - 1, day, 12));
  const dow = utc.getUTCDay();
  const offset = (dow + 6) % 7;
  return addDays(dateStr, -offset);
}

export function formatTunisKickoff(iso: string | undefined, fallback?: string): string {
  if (iso) {
    const parsed = new Date(iso);
    if (!Number.isNaN(parsed.getTime())) {
      return new Intl.DateTimeFormat("en-GB", {
        timeZone: TUNIS_TIMEZONE,
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(parsed);
    }
  }
  return fallback || "--:--";
}

export function formatLongDate(dateStr: string): string {
  const [year, month, day] = parseDateParts(dateStr);
  const utc = new Date(Date.UTC(year, month - 1, day, 12));
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(utc);
}

export function formatWeekdayShort(dateStr: string): string {
  const [year, month, day] = parseDateParts(dateStr);
  const utc = new Date(Date.UTC(year, month - 1, day, 12));
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", weekday: "short" }).format(utc);
}

export function formatMonthShort(dateStr: string): string {
  const [year, month, day] = parseDateParts(dateStr);
  const utc = new Date(Date.UTC(year, month - 1, day, 12));
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", month: "short" }).format(utc);
}

export function dayNumber(dateStr: string): string {
  const [, , day] = parseDateParts(dateStr);
  return String(day);
}

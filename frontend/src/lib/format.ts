/** Display formatting shared by the form, route cards and map popups. */

export function formatDuration(seconds: number): string {
  const totalMinutes = Math.round(seconds / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours === 0) return `${minutes} min`
  return minutes === 0 ? `${hours} h` : `${hours} h ${minutes} min`
}

export function formatMiles(miles: number): string {
  const digits = miles < 10 ? 1 : 0
  return `${miles.toLocaleString('en-US', { maximumFractionDigits: digits })} mi`
}

export function formatPounds(pounds: number): string {
  return `${Math.round(pounds).toLocaleString('en-US')} lb`
}

/** Short zone name in the browser's time zone, e.g. `CST`, at the given moment. */
export function timeZoneName(date: Date, timeZone?: string): string {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' }).formatToParts(
    date,
  )
  return parts.find((p) => p.type === 'timeZoneName')?.value ?? ''
}

/** `Sat, Dec 12, 9:00 PM CST` in the browser's time zone (or `timeZone` for tests). */
export function formatDateTime(iso: string | Date, timeZone?: string): string {
  const date = typeof iso === 'string' ? new Date(iso) : iso
  return new Intl.DateTimeFormat('en-US', {
    timeZone,
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(date)
}

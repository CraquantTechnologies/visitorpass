// The admin's days and times: one offset for every client, whatever this computer is set to.
// The server sends it (DISPLAY_UTC_OFFSET_MINUTES), so the screens and the CSV agree.
const MINUTE_MS = 60_000;
const DAY_MS = 24 * 60 * MINUTE_MS;

export function clockAt(utcOffsetMinutes) {
  // Moved by the offset and then read as UTC. Not every browser takes "+05:30" as a time zone.
  const moved = (value) => new Date(new Date(value).getTime() + utcOffsetMinutes * MINUTE_MS);
  const formatter = (options) => {
    const format = new Intl.DateTimeFormat('en-IN', { ...options, timeZone: 'UTC' });
    return (value) => format.format(moved(value));
  };
  const clock = { hour: 'numeric', minute: '2-digit' };
  return {
    // With the year, because the register goes back further than one.
    formatTime: formatter({ day: 'numeric', month: 'short', year: 'numeric', ...clock }),
    formatClock: formatter(clock),
    /** Today as 2026-12-28. */
    today: () => moved(Date.now()).toISOString().slice(0, 10),
  };
}

// Days are texts such as 2026-12-28, as date inputs and the API have them.

export const addDays = (day, count) =>
  new Date(Date.parse(day) + count * DAY_MS).toISOString().slice(0, 10);

/** How many days a range covers, both ends included. Below 1 if they are in the wrong order. */
export const daysIn = (from, to) => (Date.parse(to) - Date.parse(from)) / DAY_MS + 1;

export const FIRST_DAY = '2000-01-01';
export const LAST_DAY = '2100-12-31';

export function isDay(text) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text ?? '') || Number.isNaN(Date.parse(text))) return false;
  // Date.parse takes 30 February for a day in March.
  return addDays(text, 0) === text && text >= FIRST_DAY && text <= LAST_DAY;
}

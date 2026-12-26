// The time from which a host lets a visitor in. The server allows a future time within 24 hours;
// one minute less leaves room for the request itself.
const MINUTE_MS = 60_000;
const LATEST_MS = (24 * 60 - 1) * MINUTE_MS;

export function isAllowed(time, now = new Date()) {
  const ahead = time - now;
  return ahead > 0 && ahead <= LATEST_MS;
}

/** Whole minutes, so that the time sent is the time shown. */
export function minutesFrom(minutes, now = new Date()) {
  const time = new Date(now.getTime() + minutes * MINUTE_MS);
  time.setSeconds(0, 0);
  return time;
}

/**
 * The next time the clock shows value ("15:45"): later today, or tomorrow if that has passed.
 * null for an empty value and for the current minute, which is now and not later.
 */
export function nextClockTime(value, now = new Date()) {
  const [, hours, minutes] = value.match(/^(\d{2}):(\d{2})/) ?? [];
  if (hours === undefined) return null;
  const time = new Date(now);
  time.setHours(Number(hours), Number(minutes), 0, 0);
  if (time <= now) time.setDate(time.getDate() + 1);
  return isAllowed(time, now) ? time : null;
}

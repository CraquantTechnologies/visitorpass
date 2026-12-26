import { describe, expect, it } from 'vitest';

import { isAllowed, minutesFrom, nextClockTime } from './times.js';

const now = new Date(2026, 11, 23, 15, 30, 20);
const local = (day, hours, minutes) => new Date(2026, 11, day, hours, minutes);

describe('nextClockTime', () => {
  it.each([
    ['15:31', local(23, 15, 31)],
    ['23:59', local(23, 23, 59)],
    ['00:00', local(24, 0, 0)],
    ['09:15', local(24, 9, 15)],
    ['15:29', local(24, 15, 29)],
    ['15:45:00', local(23, 15, 45)], // some browsers add the seconds
  ])('%s is later today, or tomorrow', (value, expected) => {
    expect(nextClockTime(value, now)).toEqual(expected);
  });

  it('refuses the current minute, also at its first moment', () => {
    expect(nextClockTime('15:30', now)).toBeNull();
    expect(nextClockTime('15:30', local(23, 15, 30))).toBeNull();
  });

  it('is null without a time', () => {
    expect(nextClockTime('', now)).toBeNull();
  });
});

it('minutesFrom gives whole minutes', () => {
  expect(minutesFrom(30, now)).toEqual(local(23, 16, 0));
  expect(minutesFrom(120, now)).toEqual(local(23, 17, 30));
});

it('isAllowed: after now, and at most 23 hours 59 minutes ahead', () => {
  const ahead = (ms) => new Date(now.getTime() + ms);
  const limit = (23 * 60 + 59) * 60_000;
  expect(isAllowed(ahead(0), now)).toBe(false);
  expect(isAllowed(ahead(1), now)).toBe(true);
  expect(isAllowed(ahead(limit), now)).toBe(true);
  expect(isAllowed(ahead(limit + 1), now)).toBe(false);
});

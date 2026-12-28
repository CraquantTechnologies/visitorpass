import { afterEach, expect, it, vi } from 'vitest';

import { addDays, clockAt, daysIn, isDay } from './clock.js';

afterEach(() => vi.useRealTimers());

it('today changes at midnight in India, not at midnight UTC or here', () => {
  const { today } = clockAt(330);
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-27T18:29:59Z') });
  expect(today()).toBe('2026-12-27');
  vi.setSystemTime(new Date('2026-12-27T18:30:00Z'));
  expect(today()).toBe('2026-12-28');
});

it('shows times at the offset of the server', () => {
  expect(clockAt(330).formatTime('2026-12-27T18:35:00Z')).toMatch(/28 Dec 2026,? 12:05 am/i);
  expect(clockAt(-60).formatTime('2026-12-27T18:35:00Z')).toMatch(/27 Dec 2026,? 5:35 pm/i);
  expect(clockAt(330).formatClock('2026-12-27T18:35:00Z')).toMatch(/^12:05 am$/i);
});

it('counts days with both ends, across months and leap years', () => {
  expect(addDays('2027-01-03', -6)).toBe('2026-12-28');
  expect(daysIn('2026-12-28', '2026-12-28')).toBe(1);
  expect(daysIn('2028-02-28', '2028-03-01')).toBe(3);
  expect(daysIn('2026-12-28', '2026-12-27')).toBe(0);
});

it('knows real days', () => {
  expect(isDay('2028-02-29')).toBe(true);
  for (const text of [null, '', '2026-02-30', '2026-13-01', '28-12-2026', '0026-12-28', 'x']) {
    expect(isDay(text), String(text)).toBe(false);
  }
});

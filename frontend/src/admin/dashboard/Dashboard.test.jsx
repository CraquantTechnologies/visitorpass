import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { dashboard, NORTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure } from '../../test/fakeApi.js';

const PATH = '/admin/dashboard';

let api;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
});
afterEach(() => vi.useRealTimers());

const updated = () => screen.findByText(/^Updated 10:00 am/i);
const number = (label) => screen.getByText(label).closest('div').querySelector('dd');
const link = (label) => within(number(label)).getByRole('link').getAttribute('href');
const asked = () => api.calls.filter((call) => call.path === PATH);

async function open(path) {
  const view = openAdmin(path);
  await heading('Dashboard');
  await updated();
  return view;
}

it('is the first screen, and shows every number', async () => {
  const { address } = await open();
  expect(address()).toBe('/admin');
  expect(asked()).toHaveLength(1);
  for (const [label, value] of [
    ['Visits today', '1,240'],
    ['Inside now', '31'],
    ['Check-outs today', '22'],
    ['Forced out today', '3'],
    ['Waiting for a host', '4'],
    ['Without OTP today', '5'],
  ]) {
    expect(number(label)).toHaveTextContent(value);
  }
});

it('leads to the rows behind a number, where there is such a list', async () => {
  const { user } = await open(`/admin?site=${NORTH}`);
  const query = (href) => Object.fromEntries(new URL(href, 'http://app.test').searchParams);
  const today = { from: '2026-12-28', to: '2026-12-28', site: NORTH };
  const longAgo = { ...today, from: '2025-12-28' };
  expect(query(link('Visits today'))).toEqual(today);
  expect(query(link('Inside now'))).toEqual({ ...longAgo, status: 'inside' });
  expect(query(link('Waiting for a host'))).toEqual({
    ...longAgo,
    status: 'inside',
    approval: 'pending',
  });
  expect(link('Without OTP today')).toContain('/admin/reports/overrides?');
  expect(within(number('Check-outs today')).queryByRole('link')).toBeNull();
  expect(within(number('Forced out today')).queryByRole('link')).toBeNull();
  // The register takes the longest range that a link asks for.
  await user.click(within(number('Inside now')).getByRole('link'));
  await heading('Visits');
  await waitFor(() =>
    expect(api.bodies('/admin/visits/search').at(-1)).toEqual({
      date_from: '2025-12-28',
      date_to: '2026-12-28',
      site_id: NORTH,
      status: 'inside',
      limit: 50,
    }),
  );
});

it('shows the 24 hours with their numbers as text', async () => {
  await open();
  const table = screen.getByRole('table', { name: 'Check-ins today by hour' });
  const rows = within(table).getAllByRole('row').slice(1);
  const read = rows.map((row) => [
    within(row).getByRole('rowheader').textContent,
    within(row).getByRole('cell').textContent,
  ]);
  expect(read).toHaveLength(24);
  expect(read[0]).toEqual(['00:00', '0']);
  expect(read[8]).toEqual(['08:00', '1,000']);
  expect(read[9]).toEqual(['09:00', '240']);
  expect(read[23]).toEqual(['23:00', '0']);
  const bars = [...table.querySelectorAll('.bar')].map((bar) => bar.style.width);
  expect(bars).toEqual(['100%', '24%']);
});

it('a day without check-ins has no bars', async () => {
  api.admin.dashboard = dashboard({ visits_today: 0, by_hour: Array(24).fill(0) });
  const { container } = await open();
  expect(container.querySelectorAll('.bar')).toHaveLength(0);
});

it('never refreshes by itself, only with the button', async () => {
  vi.useRealTimers();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { user } = openAdmin();
  await screen.findByRole('table');
  const calls = api.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
  document.dispatchEvent(new Event('visibilitychange'));
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(api.calls).toHaveLength(calls);
  api.admin.dashboard = dashboard({ inside_now: 30 });
  await user.click(button('Refresh'));
  await waitFor(() => expect(number('Inside now')).toHaveTextContent('30'));
  expect(api.calls).toHaveLength(calls + 1);
});

it('the site filter stays on this screen and asks for that site only', async () => {
  const { user, address } = await open();
  await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
  await waitFor(() => expect(asked()).toHaveLength(2));
  expect(address()).toBe(`/admin?site=${NORTH}`);
  expect(Object.fromEntries(asked().at(-1).query)).toEqual({ site_id: NORTH });
  await updated();
  for (const [name, path] of [
    ['Dashboard', '/admin'],
    ['Visits', '/admin/visits'],
    ['Hosts', '/admin/hosts'],
    ['Reports', '/admin/reports'],
    ['Audit', '/admin/audit'],
    ['Settings', '/admin/settings'],
  ]) {
    expect(screen.getByRole('link', { name })).toHaveAttribute('href', `${path}?site=${NORTH}`);
  }
});

it('a failed refresh keeps the numbers and can be tried again', async () => {
  const { user } = await open();
  api.failNext(PATH, networkFailure);
  await user.click(button('Refresh'));
  await screen.findByText(/No network/);
  expect(number('Inside now')).toHaveTextContent('31');
  await user.click(button('Try again'));
  await waitFor(() => expect(screen.queryByText(/No network/)).toBeNull());
});

it('an unknown address leads here', async () => {
  const { address } = await open('/admin/nothing');
  expect(address()).toBe('/admin');
});

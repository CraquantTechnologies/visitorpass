import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { adminVisit, askedLine, NORTH, overrideLine } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure } from '../../test/fakeApi.js';

const APPROVALS = '/admin/reports/approvals';
const OVERRIDES = '/admin/reports/overrides';
const WEEK = { date_from: '2026-12-22', date_to: '2026-12-28', limit: '50' };

let api;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.visits = [adminVisit('visit-1')];
  api.admin.asked = [
    askedLine('visit-1'),
    askedLine('visit-2', {
      state: 'rejected',
      site_name: 'South plant',
      decided_at: '2026-12-28T05:05:00Z',
      minutes_to_answer: 65,
    }),
  ];
  api.admin.overridden = [
    overrideLine('visit-1', { which: 'exit', reason: 'other', note: 'Gave the phone away' }),
    overrideLine('visit-1'),
  ];
});
afterEach(() => vi.useRealTimers());

const asked = (path) =>
  api.calls.filter((call) => call.path === path).map((call) => Object.fromEntries(call.query));
const lines = () => screen.queryAllByRole('row').slice(1);
const updated = () => screen.findByText(/^Updated 10:00 am/i);
const total = (label) =>
  screen.getByText(label, { selector: 'dt' }).closest('div').querySelector('dd').textContent;

async function open(path, title) {
  const view = openAdmin(path);
  await heading(title);
  await updated();
  return view;
}

describe('approvals', () => {
  it('is the first report, with totals and rows', async () => {
    const { address } = await open('/admin/reports', 'Host approvals');
    expect(address()).toBe(APPROVALS);
    expect(asked(APPROVALS)).toEqual([WEEK]);
    expect([total('Waiting'), total('Rejected'), total('Approved')]).toEqual(['1', '1', '0']);
    const [first, second] = lines();
    expect(first).toHaveTextContent('Waiting');
    expect(second).toHaveTextContent('Asha Rao');
    expect(second).toHaveTextContent('Ravi');
    expect(second).toHaveTextContent('South plant');
    expect(second).toHaveTextContent('1 h 5 min');
    expect(second).toHaveTextContent(/28 Dec 2026,? 10:35 am/i);
  });

  it('an answer narrows the rows, not the totals, and is kept in the address', async () => {
    const { user, address } = await open(APPROVALS, 'Host approvals');
    await user.selectOptions(screen.getByLabelText('Host’s answer'), 'Rejected');
    expect(asked(APPROVALS)).toHaveLength(1);
    await user.click(button('Show report'));
    await waitFor(() => expect(lines()).toHaveLength(1));
    expect(asked(APPROVALS).at(-1)).toEqual({ ...WEEK, state: 'rejected' });
    expect(address()).toBe(`${APPROVALS}?state=rejected`);
    expect(total('Waiting')).toBe('1');
    expect(screen.getByText(/The totals cover all rows/)).toBeVisible();
  });

  it('loads more without gaps, and keeps the totals', async () => {
    api.admin.asked = Array.from({ length: 70 }, (_, i) => askedLine(`visit-${i}`));
    const { user } = await open(APPROVALS, 'Host approvals');
    expect(lines()).toHaveLength(50);
    api.failNext(APPROVALS, networkFailure);
    await user.click(button('Load more'));
    await screen.findByText(/No network/);
    expect(lines()).toHaveLength(50);
    await user.click(button('Try again'));
    await waitFor(() => expect(lines()).toHaveLength(70));
    expect(total('Waiting')).toBe('70');
    expect(asked(APPROVALS).map((query) => query.cursor)).toEqual([undefined, '50', '50']);
  });

  it('labels every value for the cards on a phone', async () => {
    await open(APPROVALS, 'Host approvals');
    const [first, ...others] = screen.getAllByRole('columnheader').map((c) => c.textContent);
    expect(first).toBe('Asked');
    for (const line of lines()) {
      const labels = within(line)
        .getAllByRole('cell')
        .map((cell) => cell.dataset.label);
      expect(labels).toEqual(others);
    }
  });
});

describe('overrides', () => {
  it('shows reason, note, guard and photo of entries and exits', async () => {
    api.admin.overridden[1].has_photo = false;
    await open(OVERRIDES, 'OTP overrides');
    expect(asked(OVERRIDES)).toEqual([WEEK]);
    expect([total('Other'), total('The SMS did not arrive')]).toEqual(['1', '1']);
    const [exit, entry] = lines();
    for (const text of ['Exit', 'Other', 'Gave the phone away', 'Ravi', 'Yes']) {
      expect(exit).toHaveTextContent(text);
    }
    for (const text of ['Entry', 'The SMS did not arrive', 'Waited five minutes', 'No']) {
      expect(entry).toHaveTextContent(text);
    }
  });

  it('a tab keeps the days and the site, but not the answer', async () => {
    const { user, address } = await open(
      `${APPROVALS}?from=2026-12-01&to=2026-12-28&site=${NORTH}&state=rejected`,
      'Host approvals',
    );
    await user.click(screen.getByRole('link', { name: 'OTP overrides' }));
    await heading('OTP overrides');
    await updated();
    expect(address()).toBe(`${OVERRIDES}?from=2026-12-01&to=2026-12-28&site=${NORTH}`);
    expect(asked(OVERRIDES)).toEqual([{ ...WEEK, date_from: '2026-12-01', site_id: NORTH }]);
  });
});

it('a visit leads back to the report, which is still there', async () => {
  const { user, address } = await open(`${OVERRIDES}?reason=other`, 'OTP overrides');
  await user.click(screen.getByRole('link', { name: /^Open visit/ }));
  await heading('Meera Nair');
  expect(address()).toBe('/admin/visits/visit-1');
  await user.click(screen.getByRole('link', { name: 'Back to the list' }));
  await heading('OTP overrides');
  expect(address()).toBe(`${OVERRIDES}?reason=other`);
  expect(lines()).toHaveLength(1);
  expect(asked(OVERRIDES)).toHaveLength(1);
});

it('the site filter stays on the report', async () => {
  const { user, address } = await open(`${APPROVALS}?state=pending`, 'Host approvals');
  await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
  await waitFor(() => expect(asked(APPROVALS).at(-1).site_id).toBe(NORTH));
  expect(address()).toBe(`${APPROVALS}?state=pending&site=${NORTH}`);
  await user.click(button('Clear filters'));
  await waitFor(() => expect(address()).toBe(`${APPROVALS}?site=${NORTH}`));
});

it.each([
  ['2026-12-28', '2026-12-27', 'The first day is after the last day.'],
  ['2026-09-27', '2026-12-28', 'Choose at most 92 days.'],
])('refuses %s to %s before asking the server', async (from, to, message) => {
  const { user } = await open(APPROVALS, 'Host approvals');
  for (const [label, value] of [
    ['From', from],
    ['To', to],
  ]) {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  }
  await user.click(button('Show report'));
  await screen.findByText(message);
  expect(asked(APPROVALS)).toHaveLength(1);
});

it('asks for nothing by itself', async () => {
  vi.useRealTimers();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  openAdmin(APPROVALS);
  await screen.findByRole('table');
  const calls = api.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
  expect(api.calls).toHaveLength(calls);
});

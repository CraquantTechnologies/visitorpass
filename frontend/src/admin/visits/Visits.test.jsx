import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { adminVisit, NORTH, SOUTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';

const SEARCH = '/admin/visits/search';
const EXPORT = '/admin/visits/export';
const WEEK = { date_from: '2026-12-22', date_to: '2026-12-28' };

let api;
let saved; // the files the export handed to the browser
beforeEach(() => {
  saved = [];
  URL.createObjectURL = (file) => {
    saved.push({ file });
    return 'blob:export';
  };
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click() {
    Object.assign(saved.at(-1), { name: this.download, href: this.href });
  });
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.visits = [
    adminVisit('visit-1'),
    adminVisit('visit-2', {
      visitor_name: 'Karan Shah',
      visitor_company: null,
      mobile: '+919000055555',
      visitor_type: 'delivery',
      site_name: 'South plant',
      gate_name: 'Dock gate',
      host_name: 'Asha Rao',
      approval_state: 'rejected',
      status: 'left',
      overridden: true,
      check_in_at: '2026-12-26T18:35:00Z',
      check_out_at: '2026-12-26T19:35:00Z',
    }),
  ];
});
afterEach(() => vi.useRealTimers());

const sent = () => api.bodies(SEARCH);
const lastSent = () => sent().at(-1);
const updated = () => screen.findByText(/^Updated 10:00 am/i);
const lines = () => screen.queryAllByRole('row').slice(1);
const names = () => lines().map((line) => within(line).getByRole('link').textContent);
const show = (user) => user.click(button('Show visits'));
const setDay = (label, value) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const text = (value) => screen.findByText(value);

async function openRegister(path = '/admin/visits') {
  const view = openAdmin(path);
  await heading('Visits');
  await updated();
  return view;
}

describe('the list', () => {
  it('opens on the last 7 days, with one POST', async () => {
    const { address } = await openRegister();
    expect(sent()).toEqual([{ ...WEEK, limit: 50 }]);
    expect(api.calls.find((call) => call.path === SEARCH).method).toBe('POST');
    expect(address()).toBe('/admin/visits');
    expect(names()).toEqual(['Meera Nair', 'Karan Shah']);
  });

  it('shows a visit in Indian time, with only the end of the mobile', async () => {
    const { container } = await openRegister();
    const [first, second] = lines();
    expect(first).toHaveTextContent('Nair Tools');
    expect(first).toHaveTextContent('…1234');
    expect(first).toHaveTextContent('Inside');
    expect(first).not.toHaveTextContent('Not asked');
    expect(second).toHaveTextContent('South plant, Dock gate');
    expect(second).toHaveTextContent('Rejected');
    expect(second).toHaveTextContent('Without OTP');
    expect(second).toHaveTextContent(/27 Dec 2026,? 12:05 am/i);
    expect(container.innerHTML).not.toContain('98765');
  });

  it('marks a visitor who was forced out by an admin, not by a guard', async () => {
    const out = { status: 'forced_out', check_out_at: '2026-12-28T04:00:00Z' };
    Object.assign(api.admin.visits[0], out, { closed_by_admin: true });
    Object.assign(api.admin.visits[1], out);
    await openRegister();
    const status = lines().map(
      (line) => line.querySelector('[data-label="Status"]').textContent,
    );
    expect(status[0]).toBe('Forced outby admin');
    expect(status[1]).not.toContain('by admin');
    expect(within(lines()[0]).getByText('by admin').tagName).toBe('SMALL');
  });

  it('labels every value for the cards on a phone', async () => {
    await openRegister();
    const columns = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    for (const line of lines()) {
      const labels = within(line)
        .getAllByRole('cell')
        .map((cell) => cell.dataset.label);
      expect(['Visitor', ...labels]).toEqual(columns);
    }
  });

  it('loads more, without gaps, and a failure keeps what is there', async () => {
    api.admin.visits = Array.from({ length: 120 }, (_, i) =>
      adminVisit(`visit-${i}`, { visitor_name: `Visitor ${i}` }),
    );
    const { user } = await openRegister();
    expect(lines()).toHaveLength(50);
    await user.click(button('Load more'));
    await waitFor(() => expect(lines()).toHaveLength(100));
    api.failNext(SEARCH, networkFailure);
    await user.click(button('Load more'));
    await text(/No network/);
    expect(lines()).toHaveLength(100);
    await user.click(button('Try again'));
    await waitFor(() => expect(lines()).toHaveLength(120));
    expect(new Set(names()).size).toBe(120);
    expect(sent().map((body) => body.cursor)).toEqual([undefined, '50', '100', '100']);
    expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
  });

  it('says when nothing matches', async () => {
    api.admin.visits = [];
    await openRegister();
    expect(screen.getByText(/No visits for these filters/)).toBeVisible();
    expect(screen.queryByRole('table')).toBeNull();
  });

  it('a failed first load can be tried again', async () => {
    api.failNext(SEARCH, () => problem(500, 'http_500'));
    const { user } = openAdmin('/admin/visits');
    await text(/Something went wrong/);
    await user.click(button('Try again'));
    await updated();
    expect(names()).toHaveLength(2);
  });

  it('never refreshes by itself, only with the button', async () => {
    vi.useRealTimers();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { user } = openAdmin('/admin/visits');
    await screen.findByRole('table');
    const calls = api.calls.length;
    await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
    document.dispatchEvent(new Event('visibilitychange'));
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(api.calls).toHaveLength(calls);
    api.admin.visits = api.admin.visits.slice(1);
    await user.click(button('Refresh'));
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
  });

  it('coming back from a visit keeps the list, the search and the place', async () => {
    const { user, address } = await openRegister();
    await user.type(screen.getByLabelText('Search'), 'karan');
    await show(user);
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
    const searches = sent().length;
    await user.click(screen.getByRole('link', { name: 'Karan Shah' }));
    await heading('Karan Shah');
    expect(address()).toBe('/admin/visits/visit-2');
    await user.click(await screen.findByRole('link', { name: 'Back to the visits' }));
    await heading('Visits');
    expect(screen.getByLabelText('Search')).toHaveValue('karan');
    expect(screen.getByRole('link', { name: 'Karan Shah' })).toHaveFocus();
    expect(sent()).toHaveLength(searches);
    // Later the focus stays where the admin put it.
    await user.clear(screen.getByLabelText('Search'));
    await show(user);
    await waitFor(() => expect(names()).toHaveLength(2));
    expect(screen.getByRole('link', { name: 'Karan Shah' })).not.toHaveFocus();
  });
});

describe('filters', () => {
  it('are sent and kept in the address only with the button', async () => {
    const { user, address } = await openRegister();
    setDay('From', '2026-12-01');
    await user.selectOptions(screen.getByLabelText('Entry gate'), 'gate-s1');
    await user.selectOptions(screen.getByLabelText('Status'), 'Left');
    await user.selectOptions(screen.getByLabelText('Visitor type'), 'Delivery');
    await user.selectOptions(screen.getByLabelText('Host’s answer'), 'Rejected');
    expect(sent()).toHaveLength(1);
    await show(user);
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
    expect(lastSent()).toEqual({
      date_from: '2026-12-01',
      date_to: '2026-12-28',
      gate_id: 'gate-s1',
      status: 'left',
      visitor_type: 'delivery',
      approval: 'rejected',
      limit: 50,
    });
    expect(Object.fromEntries(new URLSearchParams(address().split('?')[1]))).toEqual({
      from: '2026-12-01',
      to: '2026-12-28',
      gate: 'gate-s1',
      status: 'left',
      type: 'delivery',
      approval: 'rejected',
    });
    expect(button('Filters (4)')).toHaveAttribute('aria-expanded', 'false');
  });

  it('come back from the address after a reload, and with Back', async () => {
    const { user, back } = await openRegister('/admin/visits?status=left&from=2026-12-20&to=2026-12-27');
    expect(lastSent()).toEqual({
      date_from: '2026-12-20',
      date_to: '2026-12-27',
      status: 'left',
      limit: 50,
    });
    expect(screen.getByLabelText('Status')).toHaveValue('left');
    expect(screen.getByLabelText('From')).toHaveValue('2026-12-20');
    await user.click(button('Clear filters'));
    await waitFor(() => expect(lastSent()).toEqual({ ...WEEK, limit: 50 }));
    act(() => back());
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
    expect(screen.getByLabelText('Status')).toHaveValue('left');
  });

  it('leaves out what an edited address cannot mean', async () => {
    await openRegister('/admin/visits?status=gone&site=x&gate=y&from=2026-02-30&to=2026-12-27');
    expect(sent()).toEqual([{ ...WEEK, limit: 50 }]);
  });

  it('the site filter works at once, and drops a gate of another site', async () => {
    const { user, address } = await openRegister('/admin/visits?gate=gate-s1&status=left');
    await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
    await waitFor(() =>
      expect(lastSent()).toEqual({ ...WEEK, site_id: NORTH, status: 'left', limit: 50 }),
    );
    expect(address()).toBe(`/admin/visits?status=left&site=${NORTH}`);
    const gates = within(screen.getByLabelText('Entry gate')).getAllByRole('option');
    expect(gates.map((gate) => gate.textContent)).toEqual(['Any', 'Main gate']);
    await user.click(button('Clear filters'));
    await waitFor(() => expect(address()).toBe(`/admin/visits?site=${NORTH}`));
    expect(screen.getByRole('link', { name: 'Visits' })).toHaveAttribute(
      'href',
      `/admin/visits?site=${NORTH}`,
    );
  });

  it('marks what is no longer active, but offers it', async () => {
    const { user } = await openRegister();
    await user.selectOptions(screen.getByLabelText('Site'), 'South plant (no longer active)');
    await waitFor(() => expect(lastSent().site_id).toBe(SOUTH));
    expect(screen.getByRole('option', { name: 'Dock gate (no longer active)' })).toBeEnabled();
  });

  it('finds a host by name, sent in the body', async () => {
    const { user, address } = await openRegister();
    await user.type(screen.getByLabelText('Host'), 'ash{Enter}');
    expect(await screen.findByRole('button', { name: /Ashok Jain \(no longer active\)/ })).toBeVisible();
    expect(sent()).toHaveLength(1);
    await user.click(button(/Asha Rao/));
    await show(user);
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
    expect(lastSent().host_id).toBe('host-1');
    expect(address()).toBe('/admin/visits?host=host-1');
    expect(api.bodies('/admin/hosts/search')).toEqual([{ search: 'ash', limit: 10 }]);
    await user.click(button('Any host'));
    await show(user);
    await waitFor(() => expect(names()).toHaveLength(2));
  });

  it('after a reload the host is still chosen, without the name', async () => {
    await openRegister('/admin/visits?host=host-1');
    expect(lastSent().host_id).toBe('host-1');
    expect(screen.getByText('The chosen host')).toBeVisible();
  });

  it.each([
    ['2026-12-28', '2026-12-27', 'The first day is after the last day.'],
    ['2025-12-27', '2026-12-28', 'Choose at most 366 days.'],
  ])('refuses %s to %s before asking the server', async (from, to, message) => {
    const { user } = await openRegister();
    setDay('From', from);
    setDay('To', to);
    await show(user);
    await text(message);
    expect(lines()).toHaveLength(0);
    expect(sent()).toHaveLength(1);
  });

  it('takes 366 days', async () => {
    const { user } = await openRegister();
    setDay('From', '2025-12-28');
    await show(user);
    await waitFor(() => expect(lastSent().date_from).toBe('2025-12-28'));
  });

  it('searches all days only for a full mobile', async () => {
    const { user, address } = await openRegister();
    await user.click(screen.getByLabelText(/All days/));
    await show(user);
    await text(/To search all days, enter a full mobile/);
    await user.type(screen.getByLabelText('Search'), '9000055555');
    await show(user);
    await waitFor(() => expect(names()).toEqual(['Karan Shah']));
    expect(lastSent()).toEqual({ search: '9000055555', limit: 50 });
    expect(address()).toBe('/admin/visits?days=all');
  });

  it('keeps the search text in memory only', async () => {
    const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
      vi.spyOn(console, name).mockImplementation(() => {}),
    );
    const { user, address } = await openRegister();
    await user.type(screen.getByLabelText('Search'), '9876501234');
    await show(user);
    await waitFor(() => expect(lastSent().search).toBe('9876501234'));
    await user.click(button('Export CSV'));
    await text('The file was downloaded.');
    await user.click(screen.getByRole('link', { name: 'Meera Nair' }));
    await heading('Meera Nair');
    const places = [
      address(),
      window.location.href,
      JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
      ...api.calls.map((call) => call.url),
      JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
    ];
    for (const place of places) expect(place).not.toContain('9876501234');
    expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);
  });
});

describe('the export', () => {
  it('downloads the visits of the shown filters', async () => {
    const { user, address } = await openRegister('/admin/visits?status=left');
    await user.type(screen.getByLabelText('Search'), 'karan');
    await show(user);
    await waitFor(() => expect(lastSent().search).toBe('karan'));
    await user.click(button('Export CSV'));
    await text('The file was downloaded.');
    expect(api.bodies(EXPORT)).toEqual([{ ...WEEK, status: 'left', search: 'karan' }]);
    expect(api.calls.find((call) => call.path === EXPORT).method).toBe('POST');
    expect(saved).toHaveLength(1);
    expect(saved[0]).toMatchObject({
      name: 'visits-2026-12-22-to-2026-12-28.csv',
      href: 'blob:export',
    });
    expect(await saved[0].file.text()).toBe('"Visitor name"\r\n1');
    expect(address()).toBe('/admin/visits?status=left');
  });

  it.each([
    ['export_too_large', 422, /Too many rows for one file/],
    ['export_busy', 429, /Too many exports are running/],
  ])('says why the server refused: %s', async (code, status, message) => {
    const { user } = await openRegister();
    api.failNext(EXPORT, () => problem(status, code, { max_rows: 50_000 }));
    await user.click(button('Export CSV'));
    await text(message);
    expect(saved).toEqual([]);
    expect(names()).toHaveLength(2);
  });

  it.each([
    ['from=2026-09-27&to=2026-12-28', 'Choose at most 92 days for an export.'],
    ['days=all', /An export cannot cover all days/],
  ])('refuses %s before asking the server', async (query, message) => {
    const { user } = openAdmin(`/admin/visits?${query}`);
    await heading('Visits');
    await user.click(button('Export CSV'));
    await text(message);
    expect(api.count(EXPORT)).toBe(0);
  });

  it('takes 92 days', async () => {
    const { user } = await openRegister('/admin/visits?from=2026-09-28&to=2026-12-28');
    await user.click(button('Export CSV'));
    await text('The file was downloaded.');
  });
});

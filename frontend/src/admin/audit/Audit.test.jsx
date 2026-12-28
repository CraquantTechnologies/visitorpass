import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { adminVisit, auditEvent, NORTH } from '../../test/fakeAdminData.js';
import { installFakeApi, json, networkFailure, problem } from '../../test/fakeApi.js';

const SEARCH = '/admin/audit/search';
const EXPORT = '/admin/audit/export';
const VERIFY = '/admin/audit/verify';
const WEEK = { date_from: '2026-12-22', date_to: '2026-12-28' };

let api;
let saved; // the names of the files the export handed to the browser
beforeEach(() => {
  saved = [];
  URL.createObjectURL = () => 'blob:export';
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click() {
    saved.push(this.download);
  });
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.visits = [adminVisit('visit-1')];
  api.admin.events = [
    auditEvent(3, {
      actor_type: 'admin',
      actor_name: 'Asha Rao',
      action: 'settings.changed',
      entity_type: 'tenant',
      entity_id: null,
      site_name: null,
      payload: { setting: 'otp_at_check_in', old_value: false, new_value: true },
    }),
    auditEvent(2),
    auditEvent(1, { actor_name: null, action: 'new.event', entity_type: 'thing', payload: {} }),
  ];
});
afterEach(() => vi.useRealTimers());

const sent = () => api.bodies(SEARCH);
const positions = () => api.bodies(VERIFY).map((body) => body.position);
const lines = () => screen.queryAllByRole('row').slice(1);
const updated = () => screen.findByText(/^Updated 10:00 am/i);
const text = (value) => screen.findByText(value);

async function open(path = '/admin/audit') {
  const view = openAdmin(path);
  await heading('Audit trail');
  await updated();
  return view;
}

describe('the list', () => {
  it('opens on the last 7 days, and shows events in words', async () => {
    await open();
    expect(sent()).toEqual([{ ...WEEK, limit: 50 }]);
    const [setting, checkIn, unknown] = lines();
    for (const value of ['Setting changed', 'Asha Rao (admin)', 'Setting: otp_at_check_in']) {
      expect(setting).toHaveTextContent(value);
    }
    expect(setting).toHaveTextContent('Old value: false');
    expect(within(setting).queryByRole('link')).toBeNull();
    for (const value of ['Checked in', 'Ravi (guard)', 'North plant', 'visit-1']) {
      expect(checkIn).toHaveTextContent(value);
    }
    expect(checkIn).toHaveTextContent('Method: mobile_lookup');
    // Newer than this app: the code itself.
    expect(unknown).toHaveTextContent('new.event');
    expect(unknown).toHaveTextContent('thing');
  });

  it('sends the filters only with the button, and keeps them in the address', async () => {
    const { user, address } = await open();
    await user.selectOptions(screen.getByLabelText('Event'), 'Checked in');
    await user.selectOptions(screen.getByLabelText('About'), 'Visit');
    await user.selectOptions(screen.getByLabelText('Kind of person'), 'guard');
    await user.selectOptions(screen.getByLabelText('Guard or admin'), 'Ravi (guard)');
    expect(sent()).toHaveLength(1);
    await user.click(button('Show events'));
    await waitFor(() => expect(lines()).toHaveLength(1));
    expect(sent().at(-1)).toEqual({
      ...WEEK,
      action: 'visit.checked_in',
      entity_type: 'visit',
      actor_type: 'guard',
      actor_id: 'user-g1',
      limit: 50,
    });
    expect(address()).toBe(
      '/admin/audit?action=visit.checked_in&about=visit&by=guard&person=user-g1',
    );
    await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
    await waitFor(() => expect(sent().at(-1).site_id).toBe(NORTH));
    expect(address()).toContain('/admin/audit?action=visit.checked_in');
  });

  it('loads more', async () => {
    api.admin.events = Array.from({ length: 60 }, (_, i) => auditEvent(60 - i));
    const { user } = await open();
    await user.click(button('Load more'));
    await waitFor(() => expect(lines()).toHaveLength(60));
    expect(sent().at(-1)).toEqual({ ...WEEK, limit: 50, cursor: '50' });
  });

  it('refuses more than 92 days before asking the server', async () => {
    const { user } = openAdmin('/admin/audit?from=2026-09-27&to=2026-12-28');
    await text('Choose at most 92 days.');
    await user.click(button('Export CSV'));
    expect(await screen.findAllByText('Choose at most 92 days.')).toHaveLength(2);
    expect(api.count(SEARCH) + api.count(EXPORT)).toBe(0);
  });

  it('keeps the search text in memory only, also over a visit and back', async () => {
    const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
      vi.spyOn(console, name).mockImplementation(() => {}),
    );
    const { user, address } = await open();
    await user.type(screen.getByLabelText('Search'), ' ravi ');
    await user.click(button('Show events'));
    await waitFor(() => expect(sent().at(-1).search).toBe('ravi'));
    await waitFor(() => expect(lines()).toHaveLength(1));
    await user.click(button('Export CSV'));
    await text('The file was downloaded.');
    await user.click(screen.getByRole('link', { name: /^Open visit/ }));
    await heading('Meera Nair');
    const places = [
      address(),
      window.location.href,
      JSON.stringify(window.history.state),
      JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
      ...api.calls.map((call) => call.url),
      JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
    ];
    for (const place of places) expect(place).not.toMatch(/ravi/i);
    expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);

    const searches = sent().length;
    await user.click(screen.getByRole('link', { name: 'Back to the list' }));
    await heading('Audit trail');
    expect(screen.getByLabelText('Search')).toHaveValue('ravi');
    expect(lines()).toHaveLength(1);
    expect(sent()).toHaveLength(searches);
  });

  it('exports the shown filters', async () => {
    const { user } = await open('/admin/audit?action=visit.checked_in');
    await user.click(button('Export CSV'));
    await text('The file was downloaded.');
    expect(api.bodies(EXPORT)).toEqual([{ ...WEEK, action: 'visit.checked_in' }]);
    expect(saved).toEqual(['audit-2026-12-22-to-2026-12-28.csv']);
    api.failNext(EXPORT, () => problem(422, 'export_too_large', { max_rows: 50_000 }));
    await user.click(button('Export CSV'));
    await text(/Too many rows for one file/);
  });
});

describe('the check of the chain', () => {
  it('begins only with the button, and goes on to the end', async () => {
    const { user } = await open();
    expect(api.count(VERIFY)).toBe(0);
    await user.click(button('Verify chain'));
    await text('The chain is intact. Events checked: 12.');
    expect(positions()).toEqual([null, 'position-5', 'position-10']);
    expect(button('Verify chain')).toBeEnabled();
    expect(screen.queryByRole('progressbar')).toBeNull();
  });

  /** Holds every reply back until release() is called. */
  function heldBack() {
    const waiting = [];
    const real = globalThis.fetch;
    vi.stubGlobal('fetch', async (url, options) => {
      if (url.endsWith(VERIFY)) await new Promise((resolve) => waiting.push(resolve));
      return real(url, options);
    });
    return { waiting, release: () => act(async () => waiting.shift()()) };
  }

  it('shows how far it is, and Stop ends it after the current step', async () => {
    const held = heldBack();
    const { user } = await open();
    await user.click(button('Verify chain'));
    await waitFor(() => expect(held.waiting).toHaveLength(1));
    await held.release();
    await text('5 of 12 events checked');
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '5');
    await waitFor(() => expect(held.waiting).toHaveLength(1));
    await user.click(button('Stop'));
    await held.release();
    await text('Stopped. The events so far are intact.');
    expect(screen.getByText('10 of 12 events checked')).toBeVisible();
    await act(() => new Promise((resolve) => setTimeout(resolve, 100)));
    expect(positions()).toEqual([null, 'position-5']);

    await user.click(button('Continue'));
    await waitFor(() => expect(held.waiting).toHaveLength(1));
    await held.release();
    await text('The chain is intact. Events checked: 12.');
    expect(positions()).toEqual([null, 'position-5', 'position-10']);
  });

  it('waits as long as the last step took before the next one', async () => {
    const TOOK = 150;
    const times = []; // when each request came and when it was answered
    const real = globalThis.fetch;
    vi.stubGlobal('fetch', async (url, options) => {
      if (!url.endsWith(VERIFY)) return real(url, options);
      const came = performance.now();
      await new Promise((resolve) => setTimeout(resolve, TOOK));
      const reply = await real(url, options);
      times.push({ came, answered: performance.now() });
      return reply;
    });
    const { user } = await open();
    await user.click(button('Verify chain'));
    await screen.findByText(/The chain is intact/, {}, { timeout: 3000 });
    expect(times).toHaveLength(3);
    for (const [i, { came }] of times.slice(1).entries()) {
      expect(came - times[i].answered).toBeGreaterThanOrEqual(TOOK * 0.9);
    }
  });

  it('ends when the screen is left', async () => {
    const held = heldBack();
    const { user } = await open();
    await user.click(button('Verify chain'));
    await waitFor(() => expect(held.waiting).toHaveLength(1));
    await user.click(screen.getByRole('link', { name: 'Dashboard' }));
    await heading('Dashboard');
    await held.release();
    await act(() => new Promise((resolve) => setTimeout(resolve, 100)));
    expect(held.waiting).toHaveLength(0);
    expect(positions()).toEqual([null]);
  });

  it.each([
    ['content', /event 7 was changed/],
    ['missing', /event 7 is missing/],
    ['link', /event 7 does not follow/],
  ])('names the first broken event: %s', async (fault, message) => {
    api.admin.chain.broken = { seq: 7, problem: fault };
    const { user } = await open();
    await user.click(button('Verify chain'));
    expect(await text(message)).toHaveTextContent('Later events were not checked.');
    expect(screen.queryByText(/chain is intact/)).toBeNull();
    expect(positions()).toEqual([null, 'position-5']);
  });

  it('goes on from the same place after a network fault', async () => {
    const { user } = await open();
    api.failNext(
      VERIFY,
      () => json({ checked_to: 5, until: 12, done: false, broken_seq: null, problem: null, position: 'position-5' }),
      networkFailure,
    );
    await user.click(button('Verify chain'));
    await text(/No network/);
    await user.click(button('Continue'));
    await text(/The chain is intact/);
    expect(positions()).toEqual([null, 'position-5', 'position-5', 'position-10']);
  });

  it('starts again when the place is too old', async () => {
    const { user } = await open();
    api.failNext(VERIFY, () => problem(422, 'audit_position_invalid'));
    await user.click(button('Verify chain'));
    await text(/left for too long/);
    expect(screen.queryByRole('button', { name: 'Continue' })).toBeNull();
    await user.click(button('Verify chain'));
    await text(/The chain is intact/);
  });
});

it('asks for nothing by itself', async () => {
  vi.useRealTimers();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  openAdmin('/admin/audit');
  await screen.findByRole('table');
  const calls = api.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
  expect(api.calls).toHaveLength(calls);
});

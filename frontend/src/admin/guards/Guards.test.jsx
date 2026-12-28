import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { fakeDevice, fakeGuard, NORTH, SOUTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';
import { alertText, noButton } from '../../test/guard.jsx';

const SEARCH = '/admin/users/search';
const DEVICES = '/admin/devices';
const LIST = '/admin/guards';
const PHONES = '/admin/guards/devices';

let api;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.devices = [
    fakeDevice('d-1', 'user-g1', 'aaaa1111'),
    fakeDevice('d-2', 'user-g2', 'aaaa1111'),
    fakeDevice('d-3', 'user-g2', 'bbbb2222', { revoked_at: '2026-12-27T04:30:00Z' }),
    fakeDevice('d-4', 'user-g3', 'cccc3333'),
  ];
});
afterEach(() => vi.useRealTimers());

const updated = () => screen.findByText(/^Updated 10:00 am/i);
const lines = () => screen.queryAllByRole('row').slice(1);
const field = (label) => screen.getByLabelText(label);
const tab = (name) =>
  within(screen.getByRole('navigation', { name: 'Guards' })).getByRole('link', { name });

async function open(path, title) {
  const view = openAdmin(path);
  await heading(title);
  await updated();
  return view;
}

describe('the list of guards', () => {
  const sent = () => api.bodies(SEARCH);
  const names = () => lines().map((line) => within(line).getByRole('link').textContent);
  const openList = (path = LIST) => open(path, 'Guards');
  const show = (user) => user.click(button('Show guards'));

  it('loads once on opening, and shows only the end of a mobile', async () => {
    const { container } = await openList();
    expect(sent()).toEqual([{ limit: 50 }]);
    expect(api.count(DEVICES)).toBe(0);
    const [ravi, , imran] = lines();
    for (const text of ['Ravi', 'ravi', 'North plant', '••••2345', 'Active']) {
      expect(ravi).toHaveTextContent(text);
    }
    for (const text of ['Imran', 'South plant (no longer active)', '••••1111', 'Switched off']) {
      expect(imran).toHaveTextContent(text);
    }
    expect(container.innerHTML).not.toContain('98765');
  });

  it('labels every value for the cards on a phone', async () => {
    await openList();
    const columns = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    for (const line of lines()) {
      const labels = within(line)
        .getAllByRole('cell')
        .map((cell) => cell.dataset.label);
      expect(['Name', ...labels]).toEqual(columns);
    }
  });

  it('sends the search and the state only with the button', async () => {
    const { user, address } = await openList();
    await user.type(field('Search'), ' sunita-1 ');
    await user.selectOptions(field('State'), 'Active');
    expect(sent()).toHaveLength(1);
    await show(user);
    await waitFor(() => expect(names()).toEqual(['Sunita']));
    expect(sent().at(-1)).toEqual({ search: 'sunita-1', active: true, limit: 50 });
    // A name is never in the address.
    expect(address()).toBe(`${LIST}?state=active`);
    // The same again is a refresh.
    await show(user);
    await waitFor(() => expect(sent()).toHaveLength(3));
    expect(sent()[2]).toEqual(sent()[1]);

    await user.click(button('Clear filters'));
    await waitFor(() => expect(names()).toHaveLength(3));
    expect(address()).toBe(LIST);
    expect(field('Search')).toHaveValue('');
  });

  it('reads the site and the state from the address, and leaves out what it cannot mean', async () => {
    const { unmount } = await openList(`${LIST}?site=${SOUTH}&state=off`);
    expect(sent()).toEqual([{ site_id: SOUTH, active: false, limit: 50 }]);
    unmount();
    await openList(`${LIST}?site=nowhere&state=pending`);
    expect(sent().at(-1)).toEqual({ limit: 50 });
  });

  it('loads more, and a failure keeps what is there', async () => {
    api.admin.guards = Array.from({ length: 70 }, (_, i) => fakeGuard(`g-${i}`, { name: `G ${i}` }));
    api.admin.devices = [];
    const { user } = await openList();
    expect(lines()).toHaveLength(50);
    api.failNext(SEARCH, networkFailure);
    await user.click(button('Load more'));
    await alertText(/No network/);
    expect(lines()).toHaveLength(50);
    await user.click(button('Try again'));
    await waitFor(() => expect(new Set(names()).size).toBe(70));
    noButton('Load more');
  });

  it('says when nothing matches', async () => {
    api.admin.guards = [];
    await openList();
    expect(screen.getByText(/No guards for these filters/)).toBeVisible();
  });

  it('an opened guard leads back to the same list, without asking again', async () => {
    const { user, address } = await openList(`${LIST}?state=active`);
    await user.click(screen.getByRole('link', { name: 'Sunita' }));
    await heading('Sunita');
    expect(address()).toBe(`${LIST}/user-g2?state=active`);
    await user.click(screen.getByRole('link', { name: 'Back to the guards' }));
    await heading('Guards');
    expect(names()).toEqual(['Ravi', 'Sunita']);
    expect(sent()).toHaveLength(1);
  });
});

describe('the tabs', () => {
  it('keep the filters of both in the address, and the typed search in memory', async () => {
    const { user, address } = await open(`${LIST}?site=${NORTH}`, 'Guards');
    await user.type(field('Search'), 'sun');
    await user.selectOptions(field('State'), 'Active');
    await user.click(button('Show guards'));
    await waitFor(() => expect(lines()).toHaveLength(1));

    await user.click(tab('Devices'));
    await heading('Devices');
    expect(address()).toBe(`${PHONES}?site=${NORTH}&state=active`);
    expect(tab('Devices')).toHaveAttribute('aria-current', 'page');
    expect(tab('Guards')).not.toHaveAttribute('aria-current');
    await waitFor(() => expect(lines()).toHaveLength(3));
    await user.selectOptions(field('State'), 'Not blocked');
    await user.selectOptions(field('Guard'), 'Sunita');
    await user.click(button('Show devices'));
    await waitFor(() => expect(lines()).toHaveLength(1));
    const both = `site=${NORTH}&state=active&guard=user-g2&phones=open`;
    expect(address()).toBe(`${PHONES}?${both}`);

    const asked = [api.count(SEARCH), api.count(DEVICES)];
    await user.click(tab('Guards'));
    await heading('Guards');
    expect(address()).toBe(`${LIST}?${both}`);
    expect(field('Search')).toHaveValue('sun');
    expect(lines()).toHaveLength(1);
    await user.click(tab('Devices'));
    await heading('Devices');
    expect(field('Guard')).toHaveValue('user-g2');
    expect(lines()).toHaveLength(1);
    // Both lists were still there.
    expect([api.count(SEARCH), api.count(DEVICES)]).toEqual(asked);

    // Each clears its own filters only.
    await user.click(button('Clear filters'));
    await waitFor(() => expect(address()).toBe(`${PHONES}?site=${NORTH}&state=active`));
  });
});

describe('the devices', () => {
  const openPhones = (path = PHONES) => open(path, 'Devices');
  const asked = () => api.calls.filter((call) => call.path === DEVICES);
  const queries = () => asked().map(({ query }) => Object.fromEntries(query));
  const BLOCK =
    'Block phone aaaa1111, used by Sunita (sunita-1)? It is blocked for every guard, and open shifts of guards signed in on it end at once. There is no undo.';

  it('loads once on opening', async () => {
    const { container } = await openPhones();
    expect(queries()).toEqual([{ limit: '50' }]);
    expect(api.count(SEARCH)).toBe(0);
    const [first, , third, fourth] = lines();
    for (const text of ['Ravi (ravi)', 'North plant', 'aaaa1111', '9:00 am', 'Not blocked']) {
      expect(first).toHaveTextContent(text);
    }
    expect(first).toHaveTextContent('28 Dec 2026');
    expect(third).toHaveTextContent('Blocked');
    expect(within(third).queryByRole('button')).toBeNull();
    expect(fourth).toHaveTextContent('South plant (no longer active)');
    // Only the short part of the ID.
    expect(container.innerHTML).not.toContain('aaaa1111-0000');
  });

  it('sends the guard and the state only with the button', async () => {
    const { user, address } = await openPhones();
    expect([...field('Guard').options].map((option) => option.textContent)).toEqual([
      'Any guard',
      'Ravi',
      'Sunita',
      'Imran (switched off)',
    ]);
    await user.selectOptions(field('Guard'), 'Sunita');
    await user.selectOptions(field('State'), 'Blocked');
    expect(asked()).toHaveLength(1);
    await user.click(button('Show devices'));
    await waitFor(() => expect(lines()).toHaveLength(1));
    expect(queries().at(-1)).toEqual({ user_id: 'user-g2', revoked: 'true', limit: '50' });
    expect(address()).toBe(`${PHONES}?guard=user-g2&phones=blocked`);

    // A guard belongs to one site, so another site asks for any guard again.
    await user.selectOptions(field('Site'), 'North plant');
    await waitFor(() => expect(asked()).toHaveLength(3));
    expect(queries().at(-1)).toEqual({ site_id: NORTH, revoked: 'true', limit: '50' });
    expect(address()).toBe(`${PHONES}?phones=blocked&site=${NORTH}`);

    await user.click(button('Clear filters'));
    await waitFor(() => expect(lines()).toHaveLength(3));
    expect(address()).toBe(`${PHONES}?site=${NORTH}`);
  });

  it('ignores what the address cannot mean, also an admin', async () => {
    await openPhones(`${PHONES}?guard=user-boss&phones=lost`);
    expect(queries()).toEqual([{ limit: '50' }]);
  });

  it('loads more with the same filters', async () => {
    api.admin.devices = Array.from({ length: 70 }, (_, i) =>
      fakeDevice(`d-${i}`, 'user-g1', String(10000000 + i)),
    );
    const { user } = await openPhones(`${PHONES}?guard=user-g1`);
    expect(lines()).toHaveLength(50);
    await user.click(button('Load more'));
    await waitFor(() => expect(lines()).toHaveLength(70));
    expect(queries().at(-1)).toEqual({ user_id: 'user-g1', limit: '50', cursor: '50' });
    noButton('Load more');
  });

  it('says when nothing matches', async () => {
    api.admin.devices = [];
    await openPhones();
    expect(screen.getByText(/No devices for these filters/)).toBeVisible();
  });

  it('blocks a phone only after a yes, and then for every guard', async () => {
    const { user } = await openPhones();
    const second = () => within(lines()[1]).getByRole('button', { name: 'Block phone aaaa1111' });
    await user.click(second());
    expect(screen.getByText(BLOCK)).toHaveFocus();
    await user.click(button('Cancel'));
    expect(screen.queryByText(BLOCK)).toBeNull();
    expect(api.count(`${DEVICES}/d-2/revoke`)).toBe(0);

    await user.click(second());
    await user.click(button('Yes, block phone'));
    expect(await screen.findByText('Phone aaaa1111 is blocked.')).toBeVisible();
    expect(api.calls.filter(({ path }) => path === `${DEVICES}/d-2/revoke`)).toMatchObject([
      { method: 'POST', body: undefined },
    ]);
    await waitFor(() => expect(asked()).toHaveLength(2));
    await waitFor(() => expect(lines()).toHaveLength(4));
    // Ravi's row is the same phone.
    for (const line of lines().slice(0, 3)) expect(line).toHaveTextContent('Blocked');
    expect(screen.queryByRole('button', { name: 'Block phone aaaa1111' })).toBeNull();
    expect(button('Block phone cccc3333')).toBeVisible();
  });

  it('a failure keeps the question, to be answered again', async () => {
    const { user } = await openPhones();
    await user.click(within(lines()[1]).getByRole('button'));
    api.failNext(`${DEVICES}/d-2/revoke`, networkFailure, () => problem(404, 'device_not_found'));
    await user.click(button('Yes, block phone'));
    await alertText(/No network/);
    expect(screen.getByText(BLOCK)).toBeVisible();
    await user.click(button('Yes, block phone'));
    await alertText('This device was not found.');
    expect(asked()).toHaveLength(1);
    await user.click(button('Yes, block phone'));
    await screen.findByText('Phone aaaa1111 is blocked.');
  });
});

it.each([
  [LIST, 'Guards'],
  [PHONES, 'Devices'],
])('%s never refreshes by itself', async (path) => {
  vi.useRealTimers();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  openAdmin(path);
  await screen.findByRole('table');
  const calls = api.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
  expect(api.calls).toHaveLength(calls);
});

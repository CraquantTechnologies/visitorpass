import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { fakeHost, NORTH, SOUTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure } from '../../test/fakeApi.js';

const SEARCH = '/admin/hosts/search';

let api;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.hosts.push(fakeHost('host-3', { name: 'Bina Shah', site_id: NORTH, mobile: null }));
});
afterEach(() => vi.useRealTimers());

const sent = () => api.bodies(SEARCH);
const updated = () => screen.findByText(/^Updated 10:00 am/i);
const lines = () => screen.queryAllByRole('row').slice(1);
const names = () => lines().map((line) => within(line).getByRole('link').textContent);
const show = (user) => user.click(button('Show hosts'));

async function openList(path = '/admin/hosts') {
  const view = openAdmin(path);
  await heading('Hosts');
  await updated();
  return view;
}

it('loads once on opening, and shows only the end of a mobile', async () => {
  const { container } = await openList();
  expect(sent()).toEqual([{ limit: 50 }]);
  expect(api.calls.find((call) => call.path === SEARCH).method).toBe('POST');
  const [asha, ashok, bina] = lines();
  for (const text of ['Asha Rao', 'Stores', 'All sites', '••••5678', 'Active']) {
    expect(asha).toHaveTextContent(text);
  }
  for (const text of ['South plant (no longer active)', '••••0000', 'Switched off']) {
    expect(ashok).toHaveTextContent(text);
  }
  expect(bina).toHaveTextContent('No number');
  expect(bina).toHaveTextContent('North plant');
  expect(container.innerHTML).not.toContain('98123');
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
  await user.type(screen.getByLabelText('Search'), ' ash ');
  await user.selectOptions(screen.getByLabelText('State'), 'Switched off');
  expect(sent()).toHaveLength(1);
  await show(user);
  await waitFor(() => expect(names()).toEqual(['Ashok Jain']));
  expect(sent().at(-1)).toEqual({ search: 'ash', active: false, limit: 50 });
  // A name is never in the address.
  expect(address()).toBe('/admin/hosts?state=off');

  await user.selectOptions(screen.getByLabelText('State'), 'Active');
  await show(user);
  await waitFor(() => expect(names()).toEqual(['Asha Rao']));
  expect(sent().at(-1)).toEqual({ search: 'ash', active: true, limit: 50 });

  await user.click(button('Clear filters'));
  await waitFor(() => expect(names()).toHaveLength(3));
  expect(address()).toBe('/admin/hosts');
  expect(screen.getByLabelText('Search')).toHaveValue('');
});

it('the site filter stays here, and shows the hosts of every site too', async () => {
  const { user, address } = await openList();
  await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
  await waitFor(() => expect(names()).toEqual(['Asha Rao', 'Bina Shah']));
  expect(sent().at(-1)).toEqual({ site_id: NORTH, limit: 50 });
  expect(address()).toBe(`/admin/hosts?site=${NORTH}`);
  await user.selectOptions(screen.getByLabelText('State'), 'Active');
  await show(user);
  await waitFor(() => expect(address()).toBe(`/admin/hosts?site=${NORTH}&state=active`));
  await user.click(button('Clear filters'));
  await waitFor(() => expect(address()).toBe(`/admin/hosts?site=${NORTH}`));
});

it('reads the filters from the address, and leaves out what it cannot mean', async () => {
  await openList(`/admin/hosts?site=${SOUTH}&state=off`);
  expect(sent()).toEqual([{ site_id: SOUTH, active: false, limit: 50 }]);
  expect(screen.getByLabelText('State')).toHaveValue('off');
});

it('ignores a state and a site that do not exist', async () => {
  await openList('/admin/hosts?site=nowhere&state=pending');
  expect(sent()).toEqual([{ limit: 50 }]);
});

it('loads more, and a failure keeps what is there', async () => {
  api.admin.hosts = Array.from({ length: 70 }, (_, i) => fakeHost(`h-${i}`, { name: `Host ${i}` }));
  const { user } = await openList();
  expect(lines()).toHaveLength(50);
  api.failNext(SEARCH, networkFailure);
  await user.click(button('Load more'));
  await screen.findByText(/No network/);
  expect(lines()).toHaveLength(50);
  await user.click(button('Try again'));
  await waitFor(() => expect(new Set(names()).size).toBe(70));
  expect(screen.queryByRole('button', { name: 'Load more' })).toBeNull();
});

it('says when nothing matches', async () => {
  api.admin.hosts = [];
  await openList();
  expect(screen.getByText(/No hosts for these filters/)).toBeVisible();
});

it('an opened host leads back to the same list, without asking again', async () => {
  const { user, address } = await openList('/admin/hosts?state=active');
  await user.click(screen.getByRole('link', { name: 'Asha Rao' }));
  await heading('Asha Rao');
  expect(address()).toBe('/admin/hosts/host-1?state=active');
  await user.click(screen.getByRole('link', { name: 'Back to the hosts' }));
  await heading('Hosts');
  expect(names()).toEqual(['Asha Rao', 'Bina Shah']);
  expect(sent()).toHaveLength(1);
});

it('never refreshes by itself', async () => {
  vi.useRealTimers();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  openAdmin('/admin/hosts');
  await screen.findByRole('table');
  const calls = api.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
  expect(api.calls).toHaveLength(calls);
});

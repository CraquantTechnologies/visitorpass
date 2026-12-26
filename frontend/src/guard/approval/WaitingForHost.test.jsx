import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import { button, heading, openApp } from '../../test/app.jsx';
import {
  approvalOf,
  installFakeApi,
  json,
  networkFailure,
  SHIFT,
} from '../../test/fakeApi.js';
import { alertInBoth, alertText, noButton } from '../../test/guard.jsx';
import { watchOutside } from '../../test/outside.js';

const LIST = '/visits/approvals';
const STATUS = '/visits/v1/approval';

let api;
beforeEach(() => {
  api = installFakeApi();
  api.resume();
  api.shift = SHIFT;
  api.approvals = [
    approvalOf('v2', { visitor_name: 'Anil Rao', visitor_company: null }),
    approvalOf('v1'),
    approvalOf('v0', { visitor_name: 'Old One', state: 'rejected', note: 'Not today' }),
  ];
});
afterEach(() => {
  vi.useRealTimers();
  delete document.hidden;
});

async function openList() {
  const { user } = openApp();
  await user.click(await screen.findByRole('button', { name: 'Waiting for host' }));
  await screen.findByText(/^Updated/);
  return user;
}

const names = () =>
  screen.queryAllByRole('listitem').map((item) => item.firstChild.textContent);
const show = (user, label) => user.selectOptions(screen.getByLabelText('Show'), label);
const wait = (seconds) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));

async function openListWithTimers() {
  openApp();
  const open = await screen.findByRole('button', { name: 'Waiting for host' });
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  fireEvent.click(open);
  await wait(0.1);
  expect(names()).toHaveLength(2);
}

function setHidden(hidden) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'));
  });
}

it('says when nobody is waiting', async () => {
  api.approvals = [];
  await openList();
  expect(screen.getByText(en['waiting.empty'])).toBeVisible();
});

it('shows one', async () => {
  api.approvals = [approvalOf('v1')];
  await openList();
  expect(names()).toEqual(['Meera Nair']);
});

it('opens on Waiting, the newest first, with the state on every card, in both languages', async () => {
  const user = await openList();
  expect(screen.getByLabelText('Show')).toHaveDisplayValue('Waiting');
  expect(names()).toEqual(['Anil Rao', 'Meera Nair']);
  const [, meera] = screen.getAllByRole('listitem');
  expect(meera).toHaveTextContent(/Nair Tools.*Main gate · 23 Dec.*Host: Asha Rao.*Waiting for the/);
  await user.click(button('हिन्दी'));
  await heading('होस्ट का इंतज़ार');
  expect(button('खोलें: Anil Rao')).toBeVisible();
  await user.click(button('वापस'));
  await heading('आपकी शिफ़्ट चालू है');
});

it('shows the other states, one at a time', async () => {
  const user = await openList();
  await show(user, 'Rejected');
  await vi.waitFor(() => expect(names()).toEqual(['Old One']));
  expect(screen.getByRole('listitem')).toHaveTextContent('Rejected by the host');
  for (const label of ['Approved', 'Approved for later', 'No answer']) {
    await show(user, label);
    await screen.findByText(en['waiting.empty']);
  }
  const asked = api.calls.filter((call) => call.path === LIST);
  expect(new Set(asked.map((call) => call.query.get('state')))).toEqual(
    new Set(['pending', 'rejected', 'approved', 'approved_from', 'expired']),
  );
});

it('ignores the late reply for another state', async () => {
  const user = await openList();
  let reply;
  api.failNext(LIST, () => new Promise((resolve) => (reply = resolve)));
  await show(user, 'Approved');
  await show(user, 'Rejected');
  await vi.waitFor(() => expect(names()).toEqual(['Old One']));
  await act(async () => reply(json({ approvals: [approvalOf('v9')], next_cursor: null })));
  expect(names()).toEqual(['Old One']);
});

it('opens an item, which refreshes itself, and comes back to a fresh list', async () => {
  await openListWithTimers();
  const lists = api.count(LIST);
  fireEvent.click(button('Open: Meera Nair'));
  await wait(0.1);
  expect(screen.getByRole('heading', { name: 'Host’s answer' })).toBeVisible();
  expect(screen.getByText('Waiting for the host')).toBeVisible();
  expect(button('Send the link again')).toBeVisible();
  api.approvals[1].state = 'approved';
  await wait(5.1);
  expect(screen.getByText('Approved')).toBeVisible();
  await wait(60);
  expect(api.count(STATUS)).toBe(2);
  expect(api.count(LIST)).toBe(lists);

  fireEvent.click(button('Back'));
  await wait(0.1);
  expect(names()).toEqual(['Anil Rao']);
  expect(api.count(LIST)).toBe(lists + 1);
});

it('keeps the chosen state after opening an item', async () => {
  const user = await openList();
  await show(user, 'Rejected');
  await user.click(await screen.findByRole('button', { name: 'Open: Old One' }));
  await screen.findByText('Host’s note: Not today');
  noButton('Send the link again');
  await user.click(button('Back'));
  expect(screen.getByLabelText('Show')).toHaveDisplayValue('Rejected');
  expect(names()).toEqual(['Old One']);
});

it('refreshes after 30 seconds, not while hidden, and stops when it closes', async () => {
  await openListWithTimers();
  const first = api.count(LIST);
  await wait(29);
  expect(api.count(LIST)).toBe(first);
  await wait(1.1);
  expect(api.count(LIST)).toBe(first + 1);
  await wait(30.1);
  expect(api.count(LIST)).toBe(first + 2);
  setHidden(true);
  await wait(120);
  expect(api.count(LIST)).toBe(first + 2);
  setHidden(false);
  await wait(0.1);
  expect(api.count(LIST)).toBe(first + 3);
  fireEvent.click(button('Back'));
  await wait(120);
  expect(api.count(LIST)).toBe(first + 3);
});

it('loads more, and a refresh keeps the pages that are open', async () => {
  api.approvals = Array.from({ length: 130 }, (_, i) =>
    approvalOf(`c${i}`, { visitor_name: `Person ${i}` }),
  );
  await openList();
  expect(names()).toHaveLength(100);
  fireEvent.click(button('Load more'));
  await vi.waitFor(() => expect(names()).toHaveLength(130));
  noButton('Load more');
  api.approvals.shift();
  fireEvent.click(button('Refresh'));
  await vi.waitFor(() => expect(names()).toHaveLength(129));
});

it('keeps the list when a refresh fails, and can be tried again', async () => {
  const user = await openList();
  api.failNext(LIST, networkFailure);
  await user.click(button('Refresh'));
  await alertInBoth(user, 'network_error');
  expect(names()).toHaveLength(2);
  await user.click(button('Refresh'));
  await vi.waitFor(() => expect(screen.getByRole('alert')).toBeEmptyDOMElement());
});

it('a failed first load of another state does not show the old list', async () => {
  const user = await openList();
  api.failNext(LIST, networkFailure);
  await show(user, 'Rejected');
  await alertText('No network.');
  expect(names()).toEqual([]);
  await user.click(button('Refresh'));
  await vi.waitFor(() => expect(names()).toEqual(['Old One']));
});

it('nothing personal reaches the console, a URL or browser storage', async () => {
  const outside = watchOutside(api);
  const user = await openList();
  await show(user, 'Rejected');
  await user.click(await screen.findByRole('button', { name: 'Open: Old One' }));
  await screen.findByText('Host’s note: Not today');
  for (const secret of ['Old One', 'Meera', 'Asha', 'Not today']) {
    expect(outside()).not.toContain(secret);
  }
});

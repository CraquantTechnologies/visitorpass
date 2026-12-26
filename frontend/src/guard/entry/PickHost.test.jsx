import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { button, heading } from '../../test/app.jsx';
import { installFakeCamera } from '../../test/camera.js';
import { HOSTS, pickHost, toDetails } from '../../test/entry.js';
import { installFakeApi, json, networkFailure, problem, SHIFT } from '../../test/fakeApi.js';
import { alertInBoth, alertText, keysOf, noButton } from '../../test/guard.jsx';
import { watchOutside } from '../../test/outside.js';

const SEARCH = '/hosts/search';

let api;
beforeEach(() => {
  api = installFakeApi();
  installFakeCamera();
  api.resume();
  api.shift = SHIFT;
  api.hosts = HOSTS;
});
afterEach(() => vi.useRealTimers());

const names = () => screen.queryAllByRole('listitem').map((item) => item.textContent);
const searches = () => api.bodies(SEARCH).map((body) => body.search);

async function openPicker() {
  const { user } = await toDetails();
  await user.click(button('Host: No host'));
  await heading('Whom to meet?');
  await vi.waitFor(() => expect(names()).toHaveLength(api.hosts.length > 50 ? 50 : 2));
  return user;
}

/** Let time pass on the app's timers only. */
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));
const type = (value) => fireEvent.change(screen.getByLabelText('Find by name'), { target: { value } });

it('is optional: without a host nothing is sent about one, and nobody is asked', async () => {
  const { user } = await toDetails();
  await user.click(button('Check in'));
  await heading('Visitor pass');
  expect(api.bodies('/visits')[0]).not.toHaveProperty('host_id');
  expect(api.count(SEARCH)).toBe(0);
  expect(api.calls.some((call) => call.path.endsWith('/approval'))).toBe(false);
  noButton('Send the link again');
});

it('sends the chosen host, and keeps the filled form', async () => {
  const { user } = await toDetails();
  await pickHost(user);
  expect(button('Host: Asha Rao')).toBeVisible();
  expect(screen.getByLabelText('Name')).toHaveValue('Meera Nair');
  expect(screen.getByLabelText('Purpose of visit')).toHaveValue('Service');
  await user.click(button('Check in'));
  await heading('Visitor pass');
  expect(api.bodies('/visits')[0].host_id).toBe('host-1');
  expect(screen.getByText('Asha Rao')).toBeVisible();
});

it('No host takes the choice back; Back keeps it', async () => {
  const { user } = await toDetails();
  await pickHost(user);
  await user.click(button('Host: Asha Rao'));
  await user.click(button('Back'));
  await user.click(button('Host: Asha Rao'));
  await user.click(button('No host'));
  await user.click(button('Host: No host'));
  await user.click(button('Back'));
  await user.click(button('Check in'));
  await heading('Visitor pass');
  expect(api.bodies('/visits')[0]).not.toHaveProperty('host_id');
});

it('lists every host for an empty box, with name and department, in both languages', async () => {
  const user = await openPicker();
  expect(api.bodies(SEARCH)).toEqual([{ search: '', cursor: null, limit: 50 }]);
  expect(names()).toEqual(['Anil Shah ', 'Asha Rao Stores']);
  await user.click(button('हिन्दी'));
  await heading('किससे मिलना है?');
  expect(button('कोई होस्ट नहीं')).toBeVisible();
});

it('searches 300 ms after the last letter', async () => {
  await openPicker();
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  type('a');
  await wait(200);
  type('ash');
  await wait(299);
  expect(searches()).toEqual(['']);
  await wait(50);
  expect(searches()).toEqual(['', 'ash']);
  expect(names()).toEqual(['Asha Rao Stores']);
  type('ash ');
  await wait(1000);
  expect(searches()).toHaveLength(2);
  type('nobody');
  await wait(350);
  expect(screen.getByText('No host found.')).toBeVisible();
});

it('ignores the late reply to an older text', async () => {
  await openPicker();
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  let answer;
  api.failNext(SEARCH, () => new Promise((resolve) => (answer = resolve)));
  type('anil');
  await wait(350);
  type('asha');
  await wait(350);
  expect(names()).toEqual(['Asha Rao Stores']);
  await act(async () => answer(json({ hosts: [HOSTS[0]], next_cursor: null })));
  expect(names()).toEqual(['Asha Rao Stores']);
});

it('loads more with the cursor, and tries a failed page again', async () => {
  api.hosts = Array.from({ length: 70 }, (_, i) => ({ id: `h${i}`, name: `Host ${i}` }));
  const user = await openPicker();
  api.failNext(SEARCH, networkFailure);
  await user.click(button('Load more'));
  await alertInBoth(user, 'network_error');
  expect(names()).toHaveLength(50);
  await user.click(button('Try again'));
  await vi.waitFor(() => expect(names()).toHaveLength(70));
  expect(api.bodies(SEARCH).map((body) => body.cursor)).toEqual([null, 'h49', 'h49']);
  noButton('Load more');
});

it('host_not_found: the guard picks again, with the same key and form', async () => {
  const { user } = await toDetails();
  await pickHost(user);
  api.failNext('/visits', () => problem(404, 'host_not_found'));
  await user.click(button('Check in'));
  await alertInBoth(user, 'host_not_found');
  expect(button('Host: No host')).toBeVisible();
  await pickHost(user, 'Anil Shah');
  await user.click(button('Check in'));
  await heading('Visitor pass');
  expect(api.bodies('/visits').map((body) => body.host_id)).toEqual(['host-1', 'host-2']);
  expect(new Set(keysOf(api, '/visits')).size).toBe(1);
});

it('a retry after a lost reply has the same key and host, and asks the host once', async () => {
  const { user } = await toDetails();
  await pickHost(user);
  api.loseReply('/visits');
  await user.click(button('Check in'));
  await alertText('No network.');
  await user.click(button('Check in'));
  await heading('Visitor pass');
  const [first, second] = api.bodies('/visits');
  expect(second).toEqual(first);
  expect(new Set(keysOf(api, '/visits')).size).toBe(1);
  expect(api.approvals).toHaveLength(1);
});

it('another host after a lost reply warns that the entry may be saved already', async () => {
  const { user } = await toDetails();
  await pickHost(user);
  api.loseReply('/visits');
  await user.click(button('Check in'));
  await alertText('No network.');
  await pickHost(user, 'Anil Shah');
  await user.click(button('Check in'));
  await alertInBoth(user, 'idempotency_key_reused');
  expect(api.visits.size).toBe(1);
});

it('the search text and the host reach no console, URL or browser storage', async () => {
  const outside = watchOutside(api);
  const user = await openPicker();
  await user.type(screen.getByLabelText('Find by name'), 'Asha');
  await vi.waitFor(() => expect(names()).toEqual(['Asha Rao Stores']));
  await user.click(button('Asha Rao Stores'));
  await user.click(button('Check in'));
  await heading('Visitor pass');
  await screen.findByText('Waiting for the host');
  expect(searches()).toContain('Asha');
  for (const secret of ['Asha', 'Meera', '9876501234']) expect(outside()).not.toContain(secret);
});

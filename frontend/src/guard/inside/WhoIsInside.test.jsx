import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import hi from '../../i18n/hi.js';
import { button, heading, openApp } from '../../test/app.jsx';
import {
  installFakeApi,
  json,
  networkFailure,
  openVisit,
  problem,
  SHIFT,
} from '../../test/fakeApi.js';
import { alertInBoth, alertText, keysOf, noButton } from '../../test/guard.jsx';

const LIST = '/visits/on-site';
const FORCE = '/visits/v1/force-out';

let api;
beforeEach(() => {
  api = installFakeApi();
  api.resume();
  api.shift = SHIFT;
  api.inside = [
    openVisit('v2', { visitor_name: 'Anil Rao', visitor_company: null }),
    openVisit('v1'),
  ];
});
afterEach(() => {
  vi.useRealTimers();
  delete document.hidden;
});

async function openList() {
  const { user, container } = openApp();
  await user.click(await screen.findByRole('button', { name: 'Who is inside' }));
  await screen.findByText(/^Inside now/);
  return { user, container };
}

const names = () =>
  screen.queryAllByRole('listitem').map((item) => item.firstChild.textContent);

const crowd = (count) =>
  Array.from({ length: count }, (_, i) => openVisit(`c${i}`, { visitor_name: `Person ${i}` }));

/** Let seconds pass on the app's timers only. */
const wait = (seconds) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));

/** The list with faked timers from the start, so that its first timer is a fake one too. */
async function openListWithTimers() {
  openApp();
  const open = await screen.findByRole('button', { name: 'Who is inside' });
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  fireEvent.click(open);
  await wait(0.1);
  expect(screen.getByText(/^Inside now/)).toBeVisible();
}

function setHidden(hidden) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'));
  });
}

describe('list', () => {
  it('shows who is inside, the newest first, in both languages and without the mobile', async () => {
    const { user, container } = await openList();
    expect(screen.getByText('Inside now: 2')).toBeVisible();
    expect(names()).toEqual(['Anil Rao', 'Meera Nair']);
    const meera = screen.getAllByRole('listitem')[1];
    expect(meera).toHaveTextContent(/Nair Tools · Vendor.*Back gate · 23 Dec/);
    expect(container.innerHTML).not.toContain('9876501234');
    noButton('Load more');
    await user.click(button('हिन्दी'));
    expect(screen.getByText('अभी अंदर: 2')).toBeVisible();
    expect(button('फ़ोर्स आउट: Anil Rao')).toBeVisible();
    await user.click(button('वापस'));
    await heading('आपकी शिफ़्ट चालू है');
  });

  it('says when nobody is inside', async () => {
    api.inside = [];
    await openList();
    expect(screen.getByText(en['onSite.empty'])).toBeVisible();
    expect(screen.queryByLabelText('Find by name')).toBeNull();
  });

  it('filters by name only, ignoring capitals', async () => {
    const { user } = await openList();
    const field = screen.getByLabelText('Find by name');
    await user.type(field, 'MEERA');
    expect(names()).toEqual(['Meera Nair']);
    await user.clear(field);
    await user.type(field, 'v1');
    expect(names()).toEqual([]);
    expect(screen.getByText(en['onSite.noMatch'])).toBeVisible();
  });

  it('loads more, and says that the filter covers the loaded names only', async () => {
    api.inside = crowd(230);
    const { user } = await openList();
    expect(names()).toHaveLength(100);
    expect(screen.getByText(/^Showing 100 of 230/)).toBeVisible();
    fireEvent.change(screen.getByLabelText('Find by name'), { target: { value: 'person 150' } });
    expect(names()).toEqual([]);
    await user.click(button('Load more'));
    await screen.findByText(/^Showing 200 of 230/);
    expect(names()).toEqual(['Person 150']);
    fireEvent.change(screen.getByLabelText('Find by name'), { target: { value: '' } });
    await user.click(button('Load more'));
    await vi.waitFor(() => expect(names()).toHaveLength(230));
    expect(screen.queryByText(/^Showing/)).toBeNull();
    noButton('Load more');

    // A refresh keeps the pages that are open.
    api.inside.shift();
    await user.click(button('Refresh'));
    await screen.findByText('Inside now: 229');
    expect(names()).toHaveLength(229);
  });

  it('keeps the old list when a refresh fails', async () => {
    const { user } = await openList();
    api.failNext(LIST, networkFailure);
    await user.click(button('Refresh'));
    await alertInBoth(user, 'network_error');
    expect(names()).toHaveLength(2);
    await user.click(button('Refresh'));
    await vi.waitFor(() => expect(screen.getByRole('alert')).toBeEmptyDOMElement());
  });

  it('can be tried again when the first load fails', async () => {
    const { user } = openApp();
    const open = await screen.findByRole('button', { name: 'Who is inside' });
    api.failNext(LIST, networkFailure, networkFailure); // StrictMode loads twice
    await user.click(open);
    await alertText('No network.');
    await user.click(button('Refresh'));
    await screen.findByText('Inside now: 2');
  });
});

describe('refresh', () => {
  it('runs 30 seconds after the last reply and stops when the screen closes', async () => {
    await openListWithTimers();
    const first = api.count(LIST);
    api.inside.pop();
    await wait(29);
    expect(api.count(LIST)).toBe(first);
    await wait(1.1);
    expect(api.count(LIST)).toBe(first + 1);
    expect(screen.getByText('Inside now: 1')).toBeVisible();
    await wait(30.1);
    expect(api.count(LIST)).toBe(first + 2);

    fireEvent.click(button('Back'));
    await wait(120);
    expect(api.count(LIST)).toBe(first + 2);
  });

  it('pauses while Force out is open, and refreshes on the way back', async () => {
    await openListWithTimers();
    const first = api.count(LIST);
    fireEvent.click(button('Force out: Meera Nair'));
    await wait(120);
    expect(api.count(LIST)).toBe(first);
    fireEvent.click(button('Back'));
    await wait(0.1);
    expect(api.count(LIST)).toBe(first + 1);
  });

  it('pauses while the phone’s screen is off, and refreshes when it is back on', async () => {
    await openListWithTimers();
    const first = api.count(LIST);
    setHidden(true);
    await wait(120);
    expect(api.count(LIST)).toBe(first);
    setHidden(false);
    await wait(0.1);
    expect(api.count(LIST)).toBe(first + 1);
    await wait(30.1);
    expect(api.count(LIST)).toBe(first + 2);
  });

  it('an old reply does not bring back a closed visit', async () => {
    const { user } = await openList();
    const old = json({
      visits: [...api.inside],
      next_cursor: null,
      total: 2,
    });
    let answer;
    api.failNext(LIST, () => new Promise((resolve) => (answer = () => resolve(old))));
    await user.click(button('Refresh'));
    await user.click(button('Force out: Meera Nair'));
    await user.selectOptions(screen.getByLabelText('Reason'), 'Left without checking out');
    await user.click(button('Force out'));
    await screen.findByText('Meera Nair was forced out.');
    await act(async () => answer());
    expect(names()).toEqual(['Anil Rao']);
  });
});

describe('force-out', () => {
  async function openForce() {
    const { user } = await openList();
    await user.click(button('Force out: Meera Nair'));
    await heading('Force out');
    return user;
  }

  it.each([
    ['left_unseen', null],
    ['otp_not_possible', null],
    ['duplicate_entry', 'Twice'],
    ['other', 'Ambulance'],
  ])('%s', async (reason, note) => {
    api.otpRequiredOut = true; // it never asks for a code
    const user = await openForce();
    expect(button('Force out')).toBeDisabled();
    await user.selectOptions(screen.getByLabelText('Reason'), en[`force.reason.${reason}`]);
    if (reason === 'other') {
      expect(button('Force out')).toBeDisabled();
      await user.type(screen.getByLabelText('Note: what happened?'), '  ');
      expect(button('Force out')).toBeDisabled();
    }
    if (note) await user.type(screen.getByLabelText(/^Note: what happened\?/), note);
    await user.click(button('Force out'));
    await screen.findByText('Meera Nair was forced out.');
    expect(api.bodies(FORCE)).toEqual([{ reason_code: reason, note }]);
    expect(names()).toEqual(['Anil Rao']);
    await screen.findByText('Inside now: 1');
    expect(api.calls.some((call) => call.path.startsWith('/otp'))).toBe(false);
  });

  it('is in Hindi too', async () => {
    const user = await openForce();
    await user.click(button('हिन्दी'));
    await heading('फ़ोर्स आउट');
    expect(screen.getByText(hi['force.help'])).toBeVisible();
    await user.selectOptions(screen.getByLabelText(hi['otp.reason']), hi['force.reason.left_unseen']);
    await user.click(button('फ़ोर्स आउट करें'));
    await screen.findByText('Meera Nair का फ़ोर्स आउट हो गया।');
  });

  it('a retry uses the same key, and another force-out a new one', async () => {
    const user = await openForce();
    await user.selectOptions(screen.getByLabelText('Reason'), 'Left without checking out');
    api.loseReply(FORCE);
    await user.click(button('Force out'));
    await alertInBoth(user, 'network_error');
    await user.click(button('Force out'));
    await screen.findByText('Meera Nair was forced out.');
    const keys = keysOf(api, FORCE);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);

    await user.click(button('Force out: Anil Rao'));
    await user.selectOptions(screen.getByLabelText('Reason'), 'Left without checking out');
    await user.click(button('Force out'));
    await screen.findByText('Anil Rao was forced out.');
    expect(keysOf(api, '/visits/v2/force-out')[0]).not.toBe(keys[0]);
  });

  it('an edit after a lost reply says that it may be closed already', async () => {
    const user = await openForce();
    await user.selectOptions(screen.getByLabelText('Reason'), 'Left without checking out');
    api.loseReply(FORCE);
    await user.click(button('Force out'));
    await alertText('No network.');
    await user.selectOptions(screen.getByLabelText('Reason'), 'OTP is not possible');
    await user.click(button('Force out'));
    await heading('Who is inside');
    await alertInBoth(user, 'visit_maybe_closed');
    expect(names()).toEqual(['Anil Rao']);
  });

  it.each([
    [409, 'visit_not_open'],
    [404, 'visit_not_found'],
  ])('%i %s goes back to a fresh list', async (status, code) => {
    const user = await openForce();
    await user.selectOptions(screen.getByLabelText('Reason'), 'Left without checking out');
    api.failNext(FORCE, () => problem(status, code));
    api.inside.pop();
    await user.click(button('Force out'));
    await heading('Who is inside');
    await alertInBoth(user, code);
    await vi.waitFor(() => expect(names()).toEqual(['Anil Rao']));
  });

  it('no_open_shift: pick a gate, then the reason and note are still there', async () => {
    const user = await openForce();
    await user.selectOptions(screen.getByLabelText('Reason'), 'Other');
    await user.type(screen.getByLabelText('Note: what happened?'), 'Ambulance');
    api.shift = null;
    await user.click(button('Force out'));
    await heading('Pick your gate');
    await alertInBoth(user, 'no_open_shift');
    await user.click(await screen.findByRole('button', { name: 'Main gate' }));
    await heading('Force out');
    expect(screen.getByLabelText('Note: what happened?')).toHaveValue('Ambulance');
    await user.click(button('Force out'));
    await screen.findByText('Meera Nair was forced out.');
    expect(new Set(keysOf(api, FORCE)).size).toBe(1);
  });
});

it('nothing personal reaches the console, a URL or browser storage', async () => {
  const methods = ['log', 'info', 'warn', 'error', 'debug'];
  const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
  const { user } = await openList();
  await user.type(screen.getByLabelText('Find by name'), 'Meera');
  await user.click(button('Refresh'));
  await user.click(button('Force out: Meera Nair'));
  await user.selectOptions(screen.getByLabelText('Reason'), 'Other');
  await user.type(screen.getByLabelText('Note: what happened?'), 'Ambulance');
  await user.click(button('Force out'));
  await screen.findByText('Meera Nair was forced out.');
  const outside = [
    ...spies.flatMap((spy) => spy.mock.calls.flat().map(String)),
    ...api.calls.map((call) => call.url),
    JSON.stringify({ ...localStorage, ...sessionStorage }),
    window.location.href,
  ].join('\n');
  for (const secret of ['9876501234', 'Meera', 'Ambulance']) expect(outside).not.toContain(secret);
});

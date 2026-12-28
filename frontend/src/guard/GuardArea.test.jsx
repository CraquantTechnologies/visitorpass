import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { button, enterPin, heading, openApp, signIn, tapPin } from '../test/app.jsx';
import {
  BACKUP_CODE,
  GUARD,
  installFakeApi,
  json,
  networkFailure,
  problem,
  REFRESH_KEY,
  SHIFT,
} from '../test/fakeApi.js';

const alertText = (text) =>
  waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(text));

let api;
beforeEach(() => {
  api = installFakeApi();
});

describe('sign-in', () => {
  it('goes from PIN and OTP to a gate and Home', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    await user.click(button('Main gate'));
    await heading('You are on shift');
    expect(screen.getByText('Ravi')).toBeVisible();
    expect(screen.getByText('Main gate')).toBeVisible();
    expect(screen.getByText(/23 Dec/)).toHaveAttribute('datetime', '2026-12-23T06:30:00Z');
  });

  it('shows the same message for a wrong PIN and an unknown user', async () => {
    const { user } = openApp();
    await enterPin(user, { pin: '000000' });
    await alertText('Wrong company code, user code or PIN.');
    expect(screen.getByRole('status')).toHaveTextContent('0 of 6 digits entered');
    await enterPin(user, { tenant: 'nobody' });
    await alertText('Wrong company code, user code or PIN.');
  });

  it('says what to do when the account is locked', async () => {
    api.failNext('/auth/login', () => problem(401, 'account_locked'));
    const { user } = openApp();
    await enterPin(user);
    await alertText('Try again in 15 minutes or ask an admin.');
  });

  it('says plainly that there is no network', async () => {
    api.offline = true;
    const { user } = openApp();
    await enterPin(user);
    await alertText('No network.');
  });

  it('remembers the tenant code only after a successful sign-in', async () => {
    const first = openApp();
    await enterPin(first.user);
    await screen.findByLabelText('OTP');
    expect(localStorage.getItem('visitorpass.tenant_code')).toBeNull();
    await first.user.type(screen.getByLabelText('OTP'), GUARD.otp);
    await first.user.click(button('Continue'));
    await heading('Pick your gate');
    await first.user.click(button('Sign out'));
    await heading('Guard sign-in');
    first.unmount();

    openApp();
    expect(screen.getByLabelText('Company code')).toHaveValue(GUARD.tenant);
    expect(screen.getByLabelText('User code')).toHaveValue('');
  });

  it('makes one device ID per install', async () => {
    const { user } = openApp();
    await enterPin(user, { pin: '000000' });
    await alertText('Wrong');
    await enterPin(user);
    await screen.findByLabelText('OTP');
    const ids = api.calls.map((call) => call.body.device_id);
    expect(ids[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(new Set(ids).size).toBe(1);
  });
});

describe('PIN pad', () => {
  it('never puts the PIN in the page or in an input', async () => {
    const { user, container } = openApp();
    await tapPin(user, GUARD.pin);
    expect(screen.getByRole('status')).toHaveTextContent('6 of 6 digits entered');
    expect(container.innerHTML).not.toContain(GUARD.pin);
    expect(container.querySelector('input[type="password"]')).toBeNull();
    for (const input of container.querySelectorAll('input')) expect(input).toHaveValue('');
  });

  it('works with a physical keyboard', async () => {
    const { user } = openApp();
    screen.getByRole('group', { name: 'PIN (6 digits)' }).focus();
    await user.keyboard('12x3{Backspace}4567890');
    expect(screen.getByRole('status')).toHaveTextContent('6 of 6 digits entered');
  });
});

describe('one-time code', () => {
  it('uses a numeric field without autofill, and has no resend button', async () => {
    const { user } = openApp();
    await enterPin(user);
    const field = await screen.findByLabelText('OTP');
    expect(field).toHaveAttribute('inputmode', 'numeric');
    expect(field).toHaveAttribute('autocomplete', 'off');
    await user.type(field, '12ab3');
    expect(field).toHaveValue('123');
    expect(screen.queryByRole('button', { name: /resend/i })).toBeNull();
  });

  it('reports a wrong OTP and accepts the right one', async () => {
    const { user } = openApp();
    await enterPin(user);
    await user.type(await screen.findByLabelText('OTP'), '000000');
    await user.click(button('Continue'));
    await alertText('Wrong OTP.');
    await user.type(screen.getByLabelText('OTP'), GUARD.otp);
    await user.click(button('Continue'));
    await heading('Pick your gate');
  });

  it('switches to a backup code, typed on a text keyboard', async () => {
    const { user } = openApp();
    await enterPin(user);
    await screen.findByLabelText('OTP');
    await user.click(button('Use a backup code instead'));
    const field = screen.getByLabelText('Backup code');
    expect(field).toHaveAttribute('inputmode', 'text');
    await user.type(field, BACKUP_CODE);
    await user.click(button('Continue'));
    await heading('Pick your gate');
    const { body } = api.calls.find((call) => call.path === '/auth/otp/verify');
    expect(body.backup_code).toBe(BACKUP_CODE);
    expect(body).not.toHaveProperty('otp');
  });

  it.each([
    ['rate_limited', 'Too many OTPs were sent'],
    ['failed', 'The OTP could not be sent.'],
  ])('opens on the backup code when login says %s', async (status, message) => {
    api.otpStatus = status;
    const { user } = openApp();
    await enterPin(user);
    await screen.findByLabelText('Backup code');
    await alertText(message);
  });

  it('Back keeps the codes, and the PIN then sends a new OTP', async () => {
    const { user } = openApp();
    await enterPin(user);
    await screen.findByLabelText('OTP');
    await user.click(button('Back'));
    await heading('Guard sign-in');
    expect(screen.getByLabelText('User code')).toHaveValue(GUARD.user);
    await tapPin(user, GUARD.pin);
    await user.click(button('Sign in'));
    await screen.findByLabelText('OTP');
    expect(api.count('/auth/login')).toBe(2);
    expect(api.count('/auth/otp/send')).toBe(0);
  });

  it('returns to sign-in when the PIN step has expired', async () => {
    api.failNext('/auth/otp/verify', () => problem(401, 'pending_token_expired'));
    const { user } = openApp();
    await signIn(user);
    await heading('Guard sign-in');
    await alertText('That took too long.');
  });
});

describe('forced PIN change', () => {
  async function openChangePin() {
    api.mustChangePin = true;
    const { user } = openApp();
    await signIn(user);
    await heading('Change your PIN');
    return user;
  }

  async function enter(user, ...pins) {
    for (const pin of pins) {
      await tapPin(user, pin);
      await user.click(screen.getByRole('button', { name: /^(Next|Save new PIN)$/ }));
    }
  }

  it('comes before the gate, then lets the guard in', async () => {
    const user = await openChangePin();
    expect(api.count('/gates')).toBe(0);
    await enter(user, GUARD.pin, '135790', '135790');
    await heading('Pick your gate');
    expect(api.pin).toBe('135790');
  });

  it('refuses two different new PINs without calling the server', async () => {
    const user = await openChangePin();
    await enter(user, GUARD.pin, '135790', '135791');
    await alertText('The two new PINs do not match.');
    expect(screen.getByRole('group', { name: 'New PIN' })).toBeVisible();
    expect(api.count('/auth/change-pin')).toBe(0);
    await enter(user, '135790', '135790');
    await heading('Pick your gate');
  });

  it('sends a wrong current PIN once and asks for it again', async () => {
    const user = await openChangePin();
    await enter(user, '000000', '135790', '135790');
    await alertText('The current PIN is wrong.');
    expect(screen.getByRole('group', { name: 'Current PIN' })).toBeVisible();
    expect(api.count('/auth/change-pin')).toBe(1);
  });

  it('asks for another PIN when the new one is the same', async () => {
    const user = await openChangePin();
    await enter(user, GUARD.pin, GUARD.pin, GUARD.pin);
    await alertText('must be different');
    expect(screen.getByRole('group', { name: 'New PIN' })).toBeVisible();
  });

  it('also comes up when the app is reopened, and allows signing out', async () => {
    api.mustChangePin = true;
    api.resume();
    const { user } = openApp();
    await heading('Change your PIN');
    await user.click(button('Sign out'));
    await heading('Guard sign-in');
    expect(api.count('/auth/logout')).toBe(1);
  });
});

describe('gates', () => {
  it('starts a shift at the gate that was tapped', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    await user.click(button('Back gate'));
    await heading('You are on shift');
    const starts = api.calls.filter((call) => call.path === '/shifts/start');
    expect(starts.map((call) => call.body)).toEqual([{ gate_id: 'gate-back' }]);
  });

  it('is skipped when a shift is already open', async () => {
    api.resume();
    api.shift = {
      id: 'shift-1',
      gate_id: 'gate-main',
      gate_name: 'Main gate',
      started_at: '2026-12-23T06:30:00Z',
    };
    openApp();
    await heading('You are on shift');
    expect(api.count('/gates')).toBe(0);
    expect(api.count('/shifts/start')).toBe(0);
  });

  it('reloads the list when the gate has gone', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    api.gates = api.gates.slice(0, 1);
    await user.click(button('Main gate'));
    await alertText('This gate is not available.');
    await waitFor(() => expect(button('Back gate')).toBeEnabled());
    expect(screen.queryByRole('button', { name: 'Main gate' })).toBeNull();
  });

  it('says so when the site has no gates', async () => {
    api.gates = [];
    const { user } = openApp();
    await signIn(user);
    expect(await screen.findByText(/No gate is set up/)).toBeVisible();
  });
});

describe('session', () => {
  it('sign-out clears the tokens and returns to sign-in', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    await user.click(button('Main gate'));
    await heading('You are on shift');
    expect(localStorage.getItem(REFRESH_KEY)).not.toBeNull();
    await user.click(button('End shift and sign out'));
    await heading('Guard sign-in');
    expect(api.count('/auth/logout')).toBe(1);
    expect(localStorage.getItem(REFRESH_KEY)).toBeNull();
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  });

  it('sign-out without a network still clears the phone, and says so', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    api.offline = true;
    await user.click(button('Sign out'));
    await heading('Guard sign-in');
    await alertText('the server could not be reached');
    expect(localStorage.getItem(REFRESH_KEY)).toBeNull();
  });

  it('keeps the access token out of storage', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    expect(JSON.stringify({ ...localStorage })).not.toContain(api.session.access);
    expect(sessionStorage).toHaveLength(0);
  });

  it('a refused refresh returns to sign-in with a message', async () => {
    api.resume();
    api.session = null;
    openApp();
    await heading('Guard sign-in');
    await alertText('Your session has ended.');
    expect(localStorage.getItem(REFRESH_KEY)).toBeNull();
  });

  it('without a network on start, keeps the session and offers a retry', async () => {
    api.resume();
    api.offline = true;
    const { user } = openApp();
    await alertText('No network.');
    expect(localStorage.getItem(REFRESH_KEY)).not.toBeNull();
    api.offline = false;
    await user.click(button('Try again'));
    await heading('Pick your gate');
  });

  it('refreshes once when the access token runs out in use', async () => {
    const { user } = openApp();
    await signIn(user);
    await heading('Pick your gate');
    api.expireAccess();
    await user.click(button('Main gate'));
    await heading('You are on shift');
    expect(api.count('/auth/refresh')).toBe(1);
  });
});

describe('a session that was ended from outside, such as by an admin', () => {
  const screens = {
    'the start of the app': { title: null },
    'the gates': { title: 'Pick your gate', press: ['Main gate'] },
    'the PIN change': { title: 'Change your PIN', pin: true, press: [] },
    'who is inside': { shift: true, press: ['Who is inside'] },
    'the requests to hosts': { shift: true, press: ['Waiting for host'] },
    'a new visitor': { shift: true, press: ['New visitor'], mobile: true },
    'a check-out': { shift: true, press: ['Check out'], mobile: true },
  };

  it.each(Object.entries(screens))('%s goes to the sign-in, once', async (_, at) => {
    api.resume();
    api.mustChangePin = Boolean(at.pin);
    if (at.shift) api.shift = SHIFT;
    if (at.title === null) api.over = true;
    const { user } = openApp();
    if (at.title !== null) {
      await heading(at.title ?? 'You are on shift');
      api.over = true;
      for (const pin of at.pin ? [GUARD.pin, '135790', '135790'] : []) {
        await tapPin(user, pin);
        await user.click(screen.getByRole('button', { name: /^(Next|Save new PIN)$/ }));
      }
      for (const name of at.press) await user.click(button(name));
      if (at.mobile) {
        await user.type(await screen.findByLabelText('Mobile number'), '9876501234');
        await user.click(button('Continue'));
      }
    }
    await heading('Guard sign-in');
    await alertText('Your session has ended. Please sign in again.');
    expect(localStorage.getItem(REFRESH_KEY)).toBeNull();

    // Nothing goes on asking, neither by itself nor when the guard comes back to the app.
    const calls = api.calls.length;
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] });
    try {
      await act(() => vi.advanceTimersByTimeAsync(10 * 60_000));
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'));
      });
      await act(() => vi.advanceTimersByTimeAsync(60_000));
    } finally {
      vi.useRealTimers();
    }
    expect(api.calls).toHaveLength(calls);
  });

  it('a list that refreshes itself stops, and the guard can sign in again', async () => {
    api.resume();
    api.shift = SHIFT;
    const { user } = openApp();
    await heading('You are on shift');
    await user.click(button('Who is inside'));
    await screen.findByText('Inside now: 0');
    api.over = true;
    // Coming back to the app asks for the list again.
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      fireEvent.click(button('Refresh'));
      await act(() => vi.advanceTimersByTimeAsync(100));
    } finally {
      vi.useRealTimers();
    }
    await heading('Guard sign-in');
    api.over = false;
    api.shift = null;
    await signIn(user);
    await heading('Pick your gate');
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  });

  it('signing out then needs no second try', async () => {
    api.resume();
    api.shift = SHIFT;
    const { user } = openApp();
    await heading('You are on shift');
    api.over = true;
    await user.click(button('End shift and sign out'));
    await heading('Guard sign-in');
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  });
});

it('nothing secret reaches the console or an error message in a full flow', async () => {
  const methods = ['log', 'info', 'warn', 'error', 'debug'];
  const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
  api.mustChangePin = true;
  const newPin = '135790';

  const { user, container } = openApp();
  await enterPin(user, { pin: '000000' });
  await alertText('Wrong');
  await enterPin(user);
  await user.type(await screen.findByLabelText('OTP'), '000000');
  await user.click(button('Continue'));
  await alertText('Wrong OTP.');
  await user.click(button('Use a backup code instead'));
  await user.type(screen.getByLabelText('Backup code'), BACKUP_CODE);
  await user.click(button('Continue'));
  await heading('Change your PIN');
  for (const pin of [GUARD.pin, newPin, newPin]) {
    await tapPin(user, pin);
    await user.click(screen.getByRole('button', { name: /^(Next|Save new PIN)$/ }));
  }
  await heading('Pick your gate');
  api.expireAccess();
  api.failNext('/auth/refresh', networkFailure);
  api.failNext('/shifts/start', () => json({}, 500));
  await user.click(button('Main gate'));
  await alertText('Something went wrong.');
  await user.click(button('Main gate'));
  await heading('You are on shift');
  await user.click(button('End shift and sign out'));
  await heading('Guard sign-in');

  const printed = spies.flatMap((spy) => spy.mock.calls.flat().map(String)).join('\n');
  const secrets = [...api.issued, GUARD.pin, newPin, GUARD.otp, BACKUP_CODE];
  expect(api.issued.length).toBeGreaterThan(4);
  for (const secret of secrets) {
    expect(printed).not.toContain(secret);
    expect(container.innerHTML).not.toContain(secret);
    for (const { url } of api.calls) expect(url).not.toContain(secret);
  }
});

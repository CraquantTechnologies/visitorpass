import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import hi from '../../i18n/hi.js';
import { button, heading, openApp } from '../../test/app.jsx';
import { cameraFile, installFakeCamera } from '../../test/camera.js';
import {
  installFakeApi,
  networkFailure,
  openVisit,
  problem,
  SHIFT,
  VISITOR_OTP,
} from '../../test/fakeApi.js';
import { alertInBoth, alertText, keysOf, noButton } from '../../test/guard.jsx';

const MOBILE = '9876501234';
const OUT = '/visits/v1/check-out';
const PHOTO = '/visits/v1/photo';

let api;
let camera;
beforeEach(() => {
  api = installFakeApi();
  camera = installFakeCamera();
  api.resume();
  api.shift = SHIFT;
  api.inside = [openVisit('v1', { host_name: 'Asha Rao' })];
});
afterEach(() => vi.useRealTimers());

async function start() {
  const { user, container } = openApp();
  await user.click(await screen.findByRole('button', { name: 'Check out' }));
  await heading('Check out a visitor');
  return { user, container };
}

async function enterMobile(user, mobile = MOBILE) {
  const field = await screen.findByLabelText('Mobile number');
  await user.clear(field);
  await user.type(field, mobile);
  await user.click(button('Continue'));
}

async function toCard() {
  const { user, container } = await start();
  await enterMobile(user);
  if (api.otpRequiredOut) await enterOtp(user);
  await heading('Is this the visitor?');
  return { user, container };
}

async function enterOtp(user) {
  await user.type(await screen.findByLabelText('OTP'), VISITOR_OTP);
  await user.click(button('Continue'));
}

async function override(user) {
  await screen.findByLabelText('OTP');
  noButton('Continue without OTP');
  await user.click(button('Send code again'));
  await user.click(await screen.findByRole('button', { name: 'Continue without OTP' }));
  await user.selectOptions(screen.getByLabelText('Reason'), 'The SMS did not arrive');
  await user.type(screen.getByLabelText('Note: what happened?'), 'No signal');
  await user.click(button('Continue'));
}

const takeExitPhoto = async (user, container, file = cameraFile()) => {
  await heading('New photo for check-out');
  await user.upload(container.querySelector('input[type="file"]'), file);
};

const done = () => screen.findByText('Checked out');

describe('paths', () => {
  it('OTP off: mobile, card, checked out, next', async () => {
    const { user } = await toCard();
    const card = screen.getByRole('main');
    for (const text of ['Meera Nair', 'Nair Tools', 'Vendor', 'Back gate', 'Asha Rao']) {
      expect(card).toHaveTextContent(text);
    }
    expect(card.innerHTML).not.toContain(MOBILE);
    expect(await screen.findByAltText('Photo of the visitor')).toBeVisible();
    expect(camera.urls.size).toBe(1);
    await user.click(button('Check out'));

    await done();
    expect(screen.getByText('Main gate')).toBeVisible();
    expect(screen.getByText(/23 Dec/)).toHaveAttribute('datetime', '2026-12-23T09:45:00Z');
    expect(camera.urls.size).toBe(0);
    expect(api.bodies(OUT)).toEqual([{ mobile: MOBILE, otp_token: null, photo_token: null }]);
    expect(api.count('/otp/send')).toBe(0);
    noButton('Continue the check-in');

    await user.click(button('Check out another'));
    expect(await screen.findByLabelText('Mobile number')).toHaveValue('');
    await user.click(button('Back'));
    await heading('You are on shift');
  });

  it('OTP on: every OTP call says it is for the check-out', async () => {
    api.otpRequiredOut = true;
    const { user } = await toCard();
    await user.click(button('Check out'));
    await done();
    expect(api.bodies('/otp/send')).toEqual([{ mobile: MOBILE, purpose: 'check_out' }]);
    expect(api.bodies('/otp/verify')[0].purpose).toBe('check_out');
    const [first, second] = api.bodies('/checkout/lookup');
    expect(first.otp_token).toBeNull();
    expect(api.bodies(OUT)[0].otp_token).toBe(second.otp_token);
    expect(api.count('/photos')).toBe(0);
  });

  it('override: a new photo, without a tick box, then checked out', async () => {
    api.otpRequiredOut = true;
    const { user, container } = await start();
    await enterMobile(user);
    await override(user);
    await heading('Is this the visitor?');
    expect(api.bodies('/otp/override')).toEqual([
      {
        mobile: MOBILE,
        reason_code: 'sms_not_received',
        note: 'No signal',
        purpose: 'check_out',
      },
    ]);
    await user.click(button('Check out'));
    await heading('New photo for check-out');
    expect(api.count(OUT)).toBe(0);
    expect(screen.queryByRole('checkbox')).toBeNull();
    expect(screen.getByText(en['out.photoHelp'])).toBeVisible();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi['out.photoHelp'])).toBeVisible();
    await user.click(button('English'));
    await takeExitPhoto(user, container);
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await done();
    expect(api.bodies(OUT)[0].photo_token).toMatch(/^secret-photo/);
  });

  it('several people: names without photos, and only the chosen photo is loaded', async () => {
    api.inside = [
      openVisit('v2', { visitor_name: 'Anil Nair', visitor_company: null }),
      openVisit('v1'),
    ];
    const { user } = await start();
    await enterMobile(user);
    await heading('Who is leaving?');
    const names = screen.getAllByRole('listitem').map((item) => item.firstChild.textContent);
    expect(names).toEqual(['Anil Nair', 'Meera Nair']);
    expect(screen.queryByRole('img')).toBeNull();
    expect(api.calls.some((call) => call.path.endsWith('/photo'))).toBe(false);

    await user.click(button('This person: Meera Nair'));
    await screen.findByAltText('Photo of the visitor');
    // Leaving the card and coming back shows the same file again.
    await user.click(button('Back'));
    await user.click(await screen.findByRole('button', { name: 'This person: Meera Nair' }));
    await screen.findByAltText('Photo of the visitor');
    expect(api.count(PHOTO)).toBe(1);
    expect(api.count('/visits/v2/photo')).toBe(0);
    await user.click(button('Check out'));
    await done();
    expect(api.inside.map((visit) => visit.visit_id)).toEqual(['v2']);
  });

  it('shows how long someone has been inside, unless the phone’s clock is wrong', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-23T09:20:30Z') });
    const { user } = await toCard();
    expect(screen.getByText(/2 h 5 min/)).toBeVisible();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(/2 घंटे 5 मिनट/)).toBeVisible();
    await user.click(button('English'));
    vi.setSystemTime(new Date('2026-12-23T01:00:00Z'));
    await user.click(button('Back'));
    await user.click(await screen.findByRole('button', { name: 'Continue' }));
    await heading('Is this the visitor?');
    expect(screen.queryByText(/ min\)/)).toBeNull();
  });

  it('Cancel goes home and drops everything', async () => {
    const { user } = await toCard();
    await user.click(button('Cancel'));
    await heading('You are on shift');
    await user.click(button('Check out'));
    expect(await screen.findByLabelText('Mobile number')).toHaveValue('');
  });
});

describe('mobile', () => {
  it.each([
    [404, 'no_open_visit'],
    [422, 'country_code_needed'],
    [422, 'mobile_invalid'],
    [0, 'network_error'],
  ])('%i %s keeps the number', async (status, code) => {
    api.failNext('/checkout/lookup', () =>
      status ? problem(status, code) : networkFailure(),
    );
    const { user } = await start();
    await enterMobile(user);
    await alertInBoth(user, code);
    expect(screen.getByLabelText('Mobile number')).toHaveValue(MOBILE);
  });

  it('another number does not take the token of the first one along', async () => {
    api.otpRequiredOut = true;
    api.inside.push(openVisit('v2', { mobile: '9876505678', visitor_name: 'Anil' }));
    const { user } = await toCard();
    await user.click(button('Back'));
    await enterMobile(user, '9876505678');
    await screen.findByLabelText('OTP');
    expect(api.bodies('/checkout/lookup').at(-1).otp_token).toBeNull();
  });
});

describe('OTP step', () => {
  beforeEach(() => {
    api.otpRequiredOut = true;
  });

  it.each([
    [400, 'visitor_otp_invalid'],
    [400, 'visitor_otp_expired'],
    [400, 'visitor_otp_too_many_attempts'],
  ])('verify %i %s, then a new code works', async (status, code) => {
    api.failNext('/otp/verify', () => problem(status, code));
    const { user } = await start();
    await enterMobile(user);
    await enterOtp(user);
    await alertInBoth(user, code);
    await user.click(button('Send code again'));
    await screen.findByText(en['otp.sentAgain']);
    await enterOtp(user);
    await heading('Is this the visitor?');
  });

  it.each([
    [429, 'visitor_otp_rate_limited'],
    [503, 'visitor_sms_unavailable'],
  ])('send %i %s', async (status, code) => {
    api.failNext('/otp/send', () => problem(status, code));
    const { user } = await start();
    await enterMobile(user);
    await heading('Visitor’s OTP');
    await alertInBoth(user, code);
  });

  it('override_too_early is shown', async () => {
    api.failNext('/otp/override', () => problem(409, 'override_too_early'));
    const { user } = await start();
    await enterMobile(user);
    await override(user);
    await alertInBoth(user, 'override_too_early');
  });

  it('offers the override 60 seconds after the first send', async () => {
    await start();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: MOBILE } });
    fireEvent.click(button('Continue'));
    await act(() => vi.advanceTimersByTimeAsync(100));
    await act(() => vi.advanceTimersByTimeAsync(59_000));
    noButton('Continue without OTP');
    await act(() => vi.advanceTimersByTimeAsync(1_100));
    expect(button('Continue without OTP')).toBeVisible();
  });

  it('goes back to the mobile when the visit was closed meanwhile', async () => {
    const { user } = await start();
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    api.inside = [];
    await enterOtp(user);
    await heading('Check out a visitor');
    await alertInBoth(user, 'no_open_visit');
  });
});

describe('entry photo', () => {
  it('is loaded once, with the sign-in header and not from a plain link', async () => {
    await toCard();
    const image = await screen.findByAltText('Photo of the visitor');
    expect(image.src).toMatch(/^blob:/);
    const calls = api.calls.filter((call) => call.path === PHOTO);
    expect(calls).toHaveLength(1);
    expect(calls[0].token).toBe(api.session.access);
  });

  it.each([
    [404, 'photo_not_found'],
    [0, 'network_error'],
  ])('%i %s: can be loaded again, and does not block the check-out', async (status, code) => {
    api.failNext(PHOTO, () => (status ? problem(status, code) : networkFailure()));
    const { user } = await toCard();
    expect(await screen.findByText(en[`error.${code}`])).toBeVisible();
    expect(button('Check out')).toBeEnabled();
    await user.click(button('Load photo again'));
    await screen.findByAltText('Photo of the visitor');
    expect(api.count(PHOTO)).toBe(2);
    await user.click(button('Check out'));
    await done();
  });
});

describe('check-out', () => {
  it('a retry after a lost reply uses the same key; the next check-out a new one', async () => {
    api.inside.push(openVisit('v2', { mobile: '9876505678', visitor_name: 'Anil' }));
    const { user } = await toCard();
    api.loseReply(OUT);
    await user.click(button('Check out'));
    await alertInBoth(user, 'network_error');
    await user.click(button('Check out'));
    await done();
    const keys = keysOf(api, OUT);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    expect(keys[0]).toMatch(/^[A-Za-z0-9_-]{8,64}$/);

    await user.click(button('Check out another'));
    await enterMobile(user, '9876505678');
    await heading('Is this the visitor?');
    await user.click(button('Check out'));
    await done();
    expect(keysOf(api, '/visits/v2/check-out')[0]).not.toBe(keys[0]);
  });

  it.each([
    [409, 'visit_not_open'],
    [404, 'visit_not_found'],
  ])('%i %s goes back to the mobile', async (status, code) => {
    api.failNext(OUT, () => problem(status, code));
    const { user } = await toCard();
    await user.click(button('Check out'));
    await heading('Check out a visitor');
    await alertInBoth(user, code);
    expect(screen.getByLabelText('Mobile number')).toHaveValue(MOBILE);
  });

  it('no_open_shift: pick a gate, then back to the same card with the same key', async () => {
    const { user } = await toCard();
    await screen.findByAltText('Photo of the visitor');
    api.shift = null;
    await user.click(button('Check out'));
    await heading('Pick your gate');
    await alertInBoth(user, 'no_open_shift');
    await user.click(await screen.findByRole('button', { name: 'Back gate' }));
    await heading('Is this the visitor?');
    await user.click(button('Check out'));
    await done();
    expect(new Set(keysOf(api, OUT)).size).toBe(1);
    expect(api.count(PHOTO)).toBe(1);
  });

  it.each(['otp_required', 'otp_token_invalid'])(
    '%s: a new OTP, then back to the same card',
    async (code) => {
      api.otpRequiredOut = true;
      api.inside.push(openVisit('v2', { visitor_name: 'Anil Nair' }));
      const { user } = await start();
      await enterMobile(user);
      await enterOtp(user);
      await user.click(await screen.findByRole('button', { name: 'This person: Meera Nair' }));
      api.failNext(OUT, () => problem(403, code));
      await user.click(button('Check out'));
      await heading('Visitor’s OTP');
      await alertInBoth(user, code);
      await user.click(button('Send code'));
      await enterOtp(user);
      await heading('Is this the visitor?');
      expect(screen.getByText('Meera Nair')).toBeVisible();
      await user.click(button('Check out'));
      await done();
      const [old, fresh] = api.bodies(OUT).map((body) => body.otp_token);
      expect(old).not.toBe(fresh);
      expect(new Set(keysOf(api, OUT)).size).toBe(1);
      expect(api.count(PHOTO)).toBe(1);
    },
  );

  it('photo_required from the server opens the photo step', async () => {
    api.failNext(OUT, () => problem(409, 'photo_required'));
    const { user, container } = await toCard();
    await user.click(button('Check out'));
    await takeExitPhoto(user, container);
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await done();
  });

  it('photo_invalid asks for another photo; a lost connection does not', async () => {
    api.otpRequiredOut = true;
    const { user, container } = await start();
    await enterMobile(user);
    await override(user);
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await takeExitPhoto(user, container);
    api.failNext(OUT, networkFailure, () => problem(409, 'photo_invalid'));
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await alertText('No network.');
    await user.click(button('Check out'));
    await alertInBoth(user, 'photo_invalid');
    expect(api.count('/photos')).toBe(1);
    noButton('Check out');
    await takeExitPhoto(user, container);
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await done();
    expect(api.count('/photos')).toBe(2);
    expect(new Set(keysOf(api, OUT)).size).toBe(1);
  });

  it.each([
    [413, 'photo_too_large'],
    [415, 'photo_type_invalid'],
  ])('upload %i %s asks for another photo', async (status, code) => {
    api.failNext('/photos', () => problem(status, code));
    api.failNext(OUT, () => problem(409, 'photo_required'));
    const { user, container } = await toCard();
    await user.click(button('Check out'));
    await takeExitPhoto(user, container);
    await user.click(await screen.findByRole('button', { name: 'Check out' }));
    await alertInBoth(user, code);
    noButton('Check out');
  });

  it.each(['idempotency_key_reused', 'idempotency_key_expired'])(
    '%s: it may be closed already, so look in the list',
    async (code) => {
      api.failNext(OUT, () => problem(409, code));
      const { user } = await toCard();
      await user.click(button('Check out'));
      await alertInBoth(user, 'visit_maybe_closed');
      noButton('Check out');
      await user.click(button('Who is inside'));
      await screen.findByText('Inside now: 1');
    },
  );

  it('a session that ends in the middle drops the check-out', async () => {
    api.failNext(OUT, () => problem(401, 'session_ended'));
    const { user } = await toCard();
    await user.click(button('Check out'));
    await heading('Guard sign-in');
    expect(document.body.innerHTML).not.toContain('Meera');
    await waitFor(() => expect(camera.urls.size).toBe(0));
  });
});

it('nothing personal reaches the console, a URL or browser storage', async () => {
  const methods = ['log', 'info', 'warn', 'error', 'debug'];
  const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
  api.otpRequiredOut = true;
  const { user, container } = await start();
  await enterMobile(user);
  await override(user);
  await user.click(await screen.findByRole('button', { name: 'Check out' }));
  await takeExitPhoto(user, container);
  api.failNext(OUT, networkFailure);
  await user.click(await screen.findByRole('button', { name: 'Check out' }));
  await alertText('No network.');
  const tokens = api.issued.filter((token) => /visitor|photo/.test(token));
  expect(tokens).toHaveLength(2);
  for (const token of tokens) expect(container.innerHTML).not.toContain(token);
  await user.click(button('Check out'));
  await done();

  const outside = [
    ...spies.flatMap((spy) => spy.mock.calls.flat().map(String)),
    ...api.calls.map((call) => call.url),
    JSON.stringify({ ...localStorage, ...sessionStorage }),
    window.location.href,
  ].join('\n');
  for (const secret of [MOBILE, 'Meera', 'No signal', ...tokens]) {
    expect(outside).not.toContain(secret);
  }
});

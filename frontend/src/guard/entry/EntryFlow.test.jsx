import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import hi from '../../i18n/hi.js';
import { button, heading, openApp } from '../../test/app.jsx';
import { cameraFile, installFakeCamera } from '../../test/camera.js';
import { installFakeApi, json, networkFailure, problem, VISITOR_OTP } from '../../test/fakeApi.js';
import { CONSENT_TEXT, CONSENT_VERSION } from './consent.js';

const MOBILE = '9876501234';
const SAVED = [
  { id: 'visitor-1', name: 'Meera Nair', company: 'Nair Tools' },
  { id: 'visitor-2', name: 'Anil Nair', company: null },
];
const SHIFT = {
  id: 'shift-1',
  gate_id: 'gate-main',
  gate_name: 'Main gate',
  started_at: '2026-12-23T06:30:00Z',
};

let api;
let camera;
beforeEach(() => {
  api = installFakeApi();
  camera = installFakeCamera();
  api.resume();
  api.shift = SHIFT;
});
afterEach(() => vi.useRealTimers());

const alertText = (text) =>
  waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(text));
const noButton = (name) => expect(screen.queryByRole('button', { name })).toBeNull();

/** The message in English, then in Hindi after the switch. */
async function alertInBoth(user, code) {
  await alertText(en[`error.${code}`]);
  await user.click(button('हिन्दी'));
  await alertText(hi[`error.${code}`]);
  await user.click(button('English'));
}

async function start() {
  const { user, container } = openApp();
  await user.click(await screen.findByRole('button', { name: 'New visitor' }));
  await heading('Visitor’s mobile');
  return { user, container };
}

async function enterMobile(user, mobile = MOBILE) {
  await user.clear(screen.getByLabelText('Mobile number'));
  await user.type(screen.getByLabelText('Mobile number'), mobile);
  await user.click(button('Continue'));
}

async function enterOtp(user, code = VISITOR_OTP) {
  await user.type(await screen.findByLabelText('OTP'), code);
  await user.click(button('Continue'));
}

const fileInput = (container) => container.querySelector('input[type="file"]');

async function takePhoto(user, container) {
  await heading('Visitor’s photo');
  const tick = screen.getByRole('checkbox', { name: 'The visitor agrees' });
  if (!tick.checked) await user.click(tick);
  await user.upload(fileInput(container), cameraFile());
  await user.click(await screen.findByRole('button', { name: 'Use this photo' }));
}

async function fillDetails(user, name = 'Meera Nair') {
  await heading('Visitor’s details');
  await user.type(screen.getByLabelText('Name'), name);
  await user.selectOptions(screen.getByLabelText('Visitor type'), 'Vendor');
  await user.type(screen.getByLabelText('Purpose of visit'), 'Service');
}

/** From Home to a complete form, with the OTP off or on. */
async function toDetails() {
  const { user, container } = await start();
  await enterMobile(user);
  if (api.otpRequired) await enterOtp(user);
  await takePhoto(user, container);
  await fillDetails(user);
  return { user, container };
}

const keys = () =>
  api.calls.filter((call) => call.path === '/visits').map((c) => c.headers['Idempotency-Key']);

describe('paths', () => {
  it('OTP off: mobile, photo, details, pass, next visitor', async () => {
    const { user } = await toDetails();
    await user.type(screen.getByLabelText('Company (optional)'), 'Nair Tools');
    await user.selectOptions(screen.getByLabelText('ID (optional)'), 'PAN');
    expect(button('Check in')).toBeDisabled();
    await user.type(screen.getByLabelText('Last 4 characters of the ID'), '39-1k');
    await user.click(button('Check in'));

    await heading('Visitor pass');
    expect(screen.getByText('Checked in')).toBeVisible();
    expect(screen.getByText('Meera Nair')).toBeVisible();
    expect(screen.getByText('Main gate')).toBeVisible();
    expect(screen.getByText(/23 Dec/)).toHaveAttribute('datetime', '2026-12-23T07:15:00Z');
    expect(camera.urls).toContain(screen.getByAltText('Photo of the visitor').src);
    expect(api.count('/otp/send')).toBe(0);
    expect(api.bodies('/visits')).toEqual([
      {
        mobile: MOBILE,
        visitor_id: null,
        visitor_name: 'Meera Nair',
        visitor_company: 'Nair Tools',
        visitor_type: 'vendor',
        purpose: 'Service',
        id_type: 'pan',
        id_last4: '391K',
        photo_token: expect.stringMatching(/^secret-photo/),
        otp_token: null,
        consent_version: CONSENT_VERSION,
        consent_accepted: true,
      },
    ]);

    await user.click(button('Next visitor'));
    await heading('Visitor’s mobile');
    expect(screen.getByLabelText('Mobile number')).toHaveValue('');
    expect(camera.urls.size).toBe(0);
  });

  it('OTP on: the 403 opens the OTP step, and the lookup is sent again with the token', async () => {
    api.otpRequired = true;
    const { user } = await toDetails();
    expect(api.count('/otp/send')).toBe(1);
    const [first, second] = api.bodies('/visitors/lookup');
    expect(first.otp_token).toBeNull();
    expect(second.otp_token).toMatch(/^secret-visitor/);
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(api.bodies('/visits')[0].otp_token).toBe(second.otp_token);
  });

  it('override after two sends, with a reason and a note', async () => {
    api.otpRequired = true;
    const { user, container } = await start();
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    noButton('Continue without OTP');
    await user.click(button('Send code again'));
    await user.click(await screen.findByRole('button', { name: 'Continue without OTP' }));
    await user.selectOptions(screen.getByLabelText('Reason'), 'The SMS did not arrive');
    expect(button('Continue')).toBeDisabled();
    await user.type(screen.getByLabelText('Note: what happened?'), 'No signal here');
    await user.click(button('Continue'));
    await takePhoto(user, container);
    expect(api.bodies('/otp/override')).toEqual([
      { mobile: MOBILE, reason_code: 'sms_not_received', note: 'No signal here' },
    ]);
    await fillDetails(user);
    await user.click(button('Check in'));
    await heading('Visitor pass');
  });

  it('a saved visitor fills the form and sends visitor_id', async () => {
    api.visitors = SAVED;
    const { user, container } = await start();
    await enterMobile(user);
    await heading('Who is it?');
    expect(button('Anil Nair')).toBeVisible();
    await user.click(button('Meera Nair Nair Tools'));
    await takePhoto(user, container);
    await heading('Visitor’s details');
    expect(screen.getByLabelText('Name')).toHaveValue('Meera Nair');
    expect(screen.getByLabelText('Company (optional)')).toHaveValue('Nair Tools');
    await user.selectOptions(screen.getByLabelText('Visitor type'), 'Visitor');
    await user.type(screen.getByLabelText('Purpose of visit'), 'Meeting');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(api.bodies('/visits')[0].visitor_id).toBe('visitor-1');
  });

  it('New person starts with an empty form, also after picking someone first', async () => {
    api.visitors = SAVED;
    const { user, container } = await start();
    await enterMobile(user);
    await user.click(await screen.findByRole('button', { name: 'Anil Nair' }));
    await heading('Visitor’s photo');
    await user.click(button('Back'));
    await user.click(await screen.findByRole('button', { name: 'New person' }));
    await takePhoto(user, container);
    await fillDetails(user, 'Third Person');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(api.bodies('/visits')[0]).toMatchObject({
      visitor_id: null,
      visitor_name: 'Third Person',
    });
  });

  it('Cancel drops the entry', async () => {
    const { user } = await toDetails();
    await user.click(button('Cancel this entry'));
    await heading('You are on shift');
    await user.click(button('New visitor'));
    expect(screen.getByLabelText('Mobile number')).toHaveValue('');
  });
});

describe('mobile', () => {
  it.each(['mobile_invalid', 'country_code_not_allowed'])('shows %s', async (code) => {
    api.failNext('/visitors/lookup', () => problem(422, code));
    const { user } = await start();
    await enterMobile(user, '+97150');
    await alertInBoth(user, code);
    expect(screen.getByLabelText('Mobile number')).toHaveValue('+97150');
  });
});

describe('OTP step', () => {
  beforeEach(() => {
    api.otpRequired = true;
  });

  it.each([
    [400, 'visitor_otp_invalid'],
    [400, 'visitor_otp_expired'],
    [400, 'visitor_otp_too_many_attempts'],
  ])('verify %i %s', async (status, code) => {
    api.failNext('/otp/verify', () => problem(status, code));
    const { user } = await start();
    await enterMobile(user);
    await enterOtp(user);
    await alertInBoth(user, code);
    await user.click(button('Send code again'));
    expect(await screen.findByText(en['otp.sentAgain'])).toBeVisible();
    await enterOtp(user);
    await heading('Visitor’s photo');
  });

  it.each([
    [429, 'visitor_otp_rate_limited'],
    [503, 'visitor_sms_unavailable'],
  ])('first send %i %s', async (status, code) => {
    api.failNext('/otp/send', () => problem(status, code));
    const { user } = await start();
    await enterMobile(user);
    await heading('Visitor’s OTP');
    await alertInBoth(user, code);
  });

  it('"Send code again" sends one code and shows the limit when it is hit', async () => {
    const { user } = await start();
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    api.failNext('/otp/send', () => problem(429, 'visitor_otp_rate_limited'));
    await user.click(button('Send code again'));
    await alertInBoth(user, 'visitor_otp_rate_limited');
    expect(api.count('/otp/send')).toBe(2);
    // No more codes can come, so the guard needs the way out now. The server still decides.
    expect(button('Continue without OTP')).toBeVisible();
  });

  it('Back works, and Continue then sends another code that counts', async () => {
    const { user } = await start();
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    await user.click(button('Back'));
    expect(screen.getByLabelText('Mobile number')).toHaveValue(MOBILE);
    await user.click(button('Continue'));
    await screen.findByLabelText('OTP');
    expect(api.count('/otp/send')).toBe(2);
    expect(button('Continue without OTP')).toBeVisible();

    // Another number starts its own count.
    await user.click(button('Back'));
    await enterMobile(user, '9876505678');
    await screen.findByLabelText('OTP');
    noButton('Continue without OTP');
  });

  it('offers the override 60 seconds after the first send', async () => {
    const { user } = await start();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: MOBILE } });
    fireEvent.click(button('Continue'));
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(screen.getByLabelText('OTP')).toBeVisible();
    await act(() => vi.advanceTimersByTimeAsync(59_000));
    noButton('Continue without OTP');
    await act(() => vi.advanceTimersByTimeAsync(1_100));
    expect(button('Continue without OTP')).toBeVisible();
    vi.useRealTimers();
    expect(user).toBeDefined();
  });

  async function openOverride(user) {
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    await user.click(button('Send code again'));
    await user.click(await screen.findByRole('button', { name: 'Continue without OTP' }));
    await user.selectOptions(screen.getByLabelText('Reason'), 'Other');
    await user.type(screen.getByLabelText('Note: what happened?'), 'x');
  }

  it('shows override_too_early from the server', async () => {
    api.failNext('/otp/override', () => problem(409, 'override_too_early'));
    const { user } = await start();
    await openOverride(user);
    await user.click(button('Continue'));
    await alertInBoth(user, 'override_too_early');
  });

  it('goes on without an OTP if the client has just switched it off', async () => {
    const { user } = await start();
    await openOverride(user);
    api.otpRequired = false;
    await user.click(button('Continue'));
    await heading('Visitor’s photo');
  });

  it('does not use the code twice when only the lookup after it failed', async () => {
    const { user } = await start();
    await enterMobile(user);
    await screen.findByLabelText('OTP');
    api.failNext('/visitors/lookup', networkFailure);
    await enterOtp(user);
    await alertText('No network.');
    await user.click(button('Try again'));
    await heading('Visitor’s photo');
    expect(api.count('/otp/verify')).toBe(1);
  });
});

describe('photo', () => {
  async function toPhoto() {
    const { user, container } = await start();
    await enterMobile(user);
    await heading('Visitor’s photo');
    return { user, container };
  }

  it('keeps the camera off until the visitor agrees to the notice', async () => {
    const { user, container } = await toPhoto();
    expect(screen.getByText(CONSENT_TEXT.en)).toBeVisible();
    expect(button('Open camera')).toBeDisabled();
    expect(fileInput(container)).toBeDisabled();
    expect(fileInput(container)).toHaveAttribute('capture', 'environment');
    await user.click(screen.getByRole('checkbox'));
    expect(button('Open camera')).toBeEnabled();
    expect(fileInput(container)).toBeEnabled();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(CONSENT_TEXT.hi)).toBeVisible();
  });

  it('uploads the redrawn JPEG as a form, not the camera file', async () => {
    const { user, container } = await toPhoto();
    await takePhoto(user, container);
    await heading('Visitor’s details');
    const { body, headers } = api.calls.find((call) => call.path === '/photos');
    const file = body.get('file');
    expect(file.type).toBe('image/jpeg');
    expect(file.size).toBe(90_000);
    expect(headers).not.toHaveProperty('Content-Type');
  });

  it('can be taken again before it is uploaded', async () => {
    const { user, container } = await toPhoto();
    await user.click(screen.getByRole('checkbox'));
    await user.upload(fileInput(container), cameraFile());
    expect(await screen.findByRole('button', { name: 'Take again' })).toBeVisible();
    await user.upload(fileInput(container), cameraFile('broken'));
    await alertInBoth(user, 'photo_unreadable');
    noButton('Use this photo');
    expect(api.count('/photos')).toBe(0);
  });

  it.each([
    [413, 'photo_too_large'],
    [415, 'photo_type_invalid'],
  ])('upload %i %s asks for a new photo', async (status, code) => {
    api.failNext('/photos', () => problem(status, code));
    const { user, container } = await toPhoto();
    await takePhoto(user, container);
    await alertInBoth(user, code);
    noButton('Use this photo');
    await takePhoto(user, container);
    await heading('Visitor’s details');
  });

  it('keeps the photo when the network drops', async () => {
    api.failNext('/photos', networkFailure);
    const { user, container } = await toPhoto();
    await takePhoto(user, container);
    await alertText('No network.');
    await user.click(button('Use this photo'));
    await heading('Visitor’s details');
  });
});

describe('check-in', () => {
  it('a retry after a lost reply reuses the key and makes one visit', async () => {
    const { user } = await toDetails();
    api.loseReply('/visits');
    await user.click(button('Check in'));
    await alertText('No network.');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(api.visits.size).toBe(1);
    const [first, second] = keys();
    expect(first).toBe(second);
    expect(first).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('the next visitor gets a fresh key', async () => {
    const { user, container } = await toDetails();
    await user.click(button('Check in'));
    await user.click(await screen.findByRole('button', { name: 'Next visitor' }));
    await enterMobile(user, '9876505678');
    await takePhoto(user, container);
    await fillDetails(user, 'Anil');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(new Set(keys()).size).toBe(2);
    expect(api.visits.size).toBe(2);
  });

  it('an edit after a lost reply warns that the entry may be saved already', async () => {
    const { user } = await toDetails();
    api.loseReply('/visits');
    await user.click(button('Check in'));
    await alertText('No network.');
    await user.type(screen.getByLabelText('Name'), ' K');
    await user.click(button('Check in'));
    await alertInBoth(user, 'idempotency_key_reused');
    expect(en['error.idempotency_key_reused']).toMatch(/may already have been saved/);
    expect(api.visits.size).toBe(1);
    noButton('Check in');
    await user.click(button('Start a new entry'));
    await heading('Visitor’s mobile');
    expect(screen.getByLabelText('Mobile number')).toHaveValue('');
  });

  it('no_open_shift: pick a gate, then the form is still filled', async () => {
    const { user } = await toDetails();
    api.shift = null;
    await user.click(button('Check in'));
    await heading('Pick your gate');
    await alertInBoth(user, 'no_open_shift');
    await user.click(await screen.findByRole('button', { name: 'Back gate' }));
    await heading('Visitor’s details');
    expect(screen.getByLabelText('Name')).toHaveValue('Meera Nair');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(screen.getByText('Back gate')).toBeVisible();
    expect(new Set(keys()).size).toBe(1);
  });

  it.each([
    [403, 'otp_required'],
    [403, 'otp_token_invalid'],
    [400, 'visitor_otp_expired'],
  ])('%i %s: a new OTP, then straight back to the filled form', async (status, code) => {
    api.otpRequired = true;
    const { user } = await toDetails();
    api.failNext('/visits', () => problem(status, code));
    await user.click(button('Check in'));
    await heading('Visitor’s OTP');
    await alertInBoth(user, code);
    await user.click(button('Send code'));
    await enterOtp(user);
    await heading('Visitor’s details');
    expect(screen.getByLabelText('Name')).toHaveValue('Meera Nair');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    const [old, fresh] = api.bodies('/visits').map((body) => body.otp_token);
    expect(old).not.toBe(fresh);
  });

  it('photo_invalid: a new photo, then back to the filled form', async () => {
    const { user, container } = await toDetails();
    api.failNext('/visits', () => problem(409, 'photo_invalid'));
    await user.click(button('Check in'));
    await heading('Visitor’s photo');
    await alertInBoth(user, 'photo_invalid');
    await takePhoto(user, container);
    await heading('Visitor’s details');
    expect(screen.getByLabelText('Purpose of visit')).toHaveValue('Service');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    const [old, fresh] = api.bodies('/visits').map((body) => body.photo_token);
    expect(old).not.toBe(fresh);
  });

  it('visitor_not_found: the next try registers a new person', async () => {
    api.visitors = SAVED;
    const { user, container } = await start();
    await enterMobile(user);
    await user.click(await screen.findByRole('button', { name: 'Anil Nair' }));
    await takePhoto(user, container);
    await heading('Visitor’s details');
    await user.selectOptions(screen.getByLabelText('Visitor type'), 'Visitor');
    await user.type(screen.getByLabelText('Purpose of visit'), 'Meeting');
    api.failNext('/visits', () => problem(404, 'visitor_not_found'));
    await user.click(button('Check in'));
    await alertInBoth(user, 'visitor_not_found');
    await user.click(button('Check in'));
    await heading('Visitor pass');
    expect(api.bodies('/visits').map((body) => body.visitor_id)).toEqual(['visitor-2', null]);
  });

  it('a session that ends in the middle drops the entry', async () => {
    const { user } = await toDetails();
    api.failNext('/visits', () => problem(401, 'session_ended'));
    await user.click(button('Check in'));
    await heading('Guard sign-in');
    api.resume();
    expect(document.body.innerHTML).not.toContain('Meera');
  });
});

it('nothing personal reaches the console, a URL or browser storage', async () => {
  const methods = ['log', 'info', 'warn', 'error', 'debug'];
  const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
  api.otpRequired = true;
  const { user, container } = await toDetails();
  api.failNext('/visits', () => json({}, 500));
  await user.click(button('Check in'));
  await alertText('Something went wrong.');
  const tokens = api.issued.filter((token) => /visitor|photo/.test(token));
  expect(tokens).toHaveLength(2);
  for (const token of tokens) expect(container.innerHTML).not.toContain(token);
  await user.click(button('Check in'));
  await heading('Visitor pass');

  const outside = [
    ...spies.flatMap((spy) => spy.mock.calls.flat().map(String)),
    ...api.calls.map((call) => call.url),
    JSON.stringify({ ...localStorage, ...sessionStorage }),
    window.location.href,
  ].join('\n');
  for (const secret of [MOBILE, 'Meera', VISITOR_OTP, ...tokens]) {
    expect(outside).not.toContain(secret);
  }
});

it('the pass shows only the end of the mobile, and nothing of it stays for the next visitor', async () => {
  const spies = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
    vi.spyOn(console, name).mockImplementation(() => {}),
  );
  const { user, container } = await toDetails();
  await user.type(screen.getByLabelText('Company (optional)'), 'Nair Tools');
  await user.click(button('Check in'));
  await heading('Visitor pass');
  for (const shown of ['Nair Tools', 'Service', '•••• 1234']) {
    expect(screen.getByText(shown)).toBeVisible();
  }
  expect(container.innerHTML).not.toContain(MOBILE);

  await user.click(button('Next visitor'));
  await heading('Visitor’s mobile');
  expect(screen.getByLabelText('Mobile number')).toHaveValue('');
  const outside = [
    ...spies.flatMap((spy) => spy.mock.calls.flat().map(String)),
    ...api.calls.map((call) => call.url),
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }, window.history.state]),
    window.location.href,
  ].join('\n');
  for (const secret of ['Nair', 'Service', '1234']) {
    expect(container.innerHTML).not.toContain(secret);
    expect(outside).not.toContain(secret);
  }
});

it('the placeholder notice exists in both languages and has a valid version', () => {
  expect(CONSENT_VERSION).toMatch(/^[A-Za-z0-9._-]{1,32}$/);
  expect(CONSENT_TEXT.en).not.toBe('');
  expect(CONSENT_TEXT.hi).toMatch(/[\u0900-\u097F]/);
});

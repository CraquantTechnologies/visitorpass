import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import hi from '../../i18n/hi.js';
import { button, heading } from '../../test/app.jsx';
import { installFakeCamera } from '../../test/camera.js';
import { HOSTS, pickHost, toDetails } from '../../test/entry.js';
import { installFakeApi, json, networkFailure, problem, SHIFT } from '../../test/fakeApi.js';
import { alertInBoth, alertText, keysOf, noButton } from '../../test/guard.jsx';
import { watchOutside } from '../../test/outside.js';

const STATUS = '/visits/visit-1/approval';
const RESEND = '/visits/visit-1/resend-link';
const AGAIN = 'Send the link again';

let api;
beforeEach(() => {
  api = installFakeApi();
  installFakeCamera();
  api.resume();
  api.shift = SHIFT;
  api.hosts = HOSTS;
});
afterEach(() => {
  vi.useRealTimers();
  delete document.hidden;
});

/** What the server says from now on. */
const answer = (changes) => Object.assign(api.approvals[0], changes);

/** A reply to the first question, before the pass opens. */
const answersWith = (changes) =>
  api.failNext(STATUS, () => json({ ...api.approvals[0], ...changes }));

async function toPass() {
  const { user } = await toDetails();
  await pickHost(user);
  await user.click(button('Check in'));
  await heading('Visitor pass');
  return user;
}

const wait = (seconds) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));

/** The pass with faked timers from the start, so that its first timer is a fake one too. */
async function toPassWithTimers() {
  const { user } = await toDetails();
  await pickHost(user);
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  fireEvent.click(button('Check in'));
  await wait(0.1);
  await wait(0.1);
  expect(api.count(STATUS)).toBe(1);
}

function setHidden(hidden) {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'));
  });
}

function at(hours, minutes, days = 0) {
  const time = new Date();
  time.setDate(time.getDate() + days);
  time.setHours(hours, minutes, 0, 0);
  return time.toISOString();
}

describe('state on the pass', () => {
  it.each([
    ['none', false],
    ['pending', true],
    ['approved', false],
    ['rejected', false],
    ['expired', true],
  ])('%s, in both languages; the visitor is still checked in', async (state, canResend) => {
    answersWith({ state });
    const user = await toPass();
    expect(await screen.findByText(en[`approval.state.${state}`])).toBeVisible();
    expect(screen.getByText('Checked in')).toBeVisible();
    expect(screen.queryAllByRole('button', { name: AGAIN })).toHaveLength(canResend ? 1 : 0);
    expect(screen.queryAllByText(en['approval.youDecide'])).toHaveLength(
      state === 'approved' ? 0 : 1,
    );
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi[`approval.state.${state}`])).toBeVisible();
  });

  it('approved from a time today shows the time only', async () => {
    answersWith({ state: 'approved_from', approve_from: at(15, 30) });
    await toPass();
    expect(await screen.findByText(/^Approved, wait until 3:30\s?pm$/i)).toBeVisible();
    noButton(AGAIN);
  });

  it('approved from a time tomorrow shows the date too', async () => {
    const time = at(9, 15, 1);
    answersWith({ state: 'approved_from', approve_from: time });
    await toPass();
    const text = await screen.findByText(/^Approved, wait until .*9:15\s?am$/i);
    expect(text).toHaveTextContent(`until ${new Date(time).getDate()} `);
  });

  it('rejected shows the host’s note', async () => {
    answersWith({ state: 'rejected', note: 'Come on Monday' });
    await toPass();
    expect(await screen.findByText('Host’s note: Come on Monday')).toBeVisible();
  });

  it.each(['queued', 'sent', 'failed', 'limited', 'cancelled'])('SMS %s', async (sms_status) => {
    answersWith({ sms_status });
    const user = await toPass();
    expect(await screen.findByText(en[`approval.sms.${sms_status}`])).toBeVisible();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi[`approval.sms.${sms_status}`])).toBeVisible();
  });

  it('says nothing about the SMS once the host has answered', async () => {
    answersWith({ state: 'approved' });
    await toPass();
    await screen.findByText('Approved');
    expect(screen.queryByText(en['approval.sms.sent'])).toBeNull();
  });
});

describe('refresh', () => {
  it('asks every 5 seconds while pending, and stops when the host has answered', async () => {
    await toPassWithTimers();
    await wait(4.7);
    expect(api.count(STATUS)).toBe(1);
    await wait(0.4);
    expect(api.count(STATUS)).toBe(2);
    // Every reply of the fake server is instant; the timer must start again after each one.
    await wait(5.1);
    await wait(5.1);
    expect(api.count(STATUS)).toBe(4);
    answer({ state: 'approved' });
    await wait(5.1);
    expect(screen.getByText('Approved')).toBeVisible();
    await wait(60);
    expect(api.count(STATUS)).toBe(5);
  });

  it('stops when the request expires', async () => {
    await toPassWithTimers();
    answer({ state: 'expired' });
    await wait(5.1);
    expect(screen.getByText(en['approval.state.expired'])).toBeVisible();
    await wait(60);
    expect(api.count(STATUS)).toBe(2);
  });

  it('pauses while the phone’s screen is off, and asks at once when it is back on', async () => {
    await toPassWithTimers();
    setHidden(true);
    await wait(60);
    expect(api.count(STATUS)).toBe(1);
    setHidden(false);
    await wait(0.1);
    expect(api.count(STATUS)).toBe(2);
    await wait(5.1);
    expect(api.count(STATUS)).toBe(3);
  });

  it('stops when the screen closes', async () => {
    await toPassWithTimers();
    fireEvent.click(button('Home'));
    await wait(60);
    expect(api.count(STATUS)).toBe(1);
  });

  it('goes on after a network error and keeps the last state', async () => {
    await toPassWithTimers();
    api.failNext(STATUS, networkFailure);
    await wait(5.1);
    expect(screen.getByRole('alert')).toHaveTextContent('No network.');
    expect(screen.getByText('Waiting for the host')).toBeVisible();
    await wait(5.1);
    expect(api.count(STATUS)).toBe(3);
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  });

  it('a slow reply is waited for, not overtaken', async () => {
    await toPassWithTimers();
    let reply;
    api.failNext(STATUS, () => new Promise((resolve) => (reply = resolve)));
    await wait(5.1);
    await wait(9);
    expect(api.count(STATUS)).toBe(2);
    await act(async () => reply(json({ ...api.approvals[0], state: 'rejected' })));
    expect(screen.getByText('Rejected by the host')).toBeVisible();
  });
});

describe('resend', () => {
  it('has a new key for every press', async () => {
    const user = await toPass();
    await user.click(await screen.findByRole('button', { name: AGAIN }));
    await screen.findByText(en['approval.resent']);
    await user.click(await screen.findByRole('button', { name: AGAIN }));
    await vi.waitFor(() => expect(api.approvals[0].links_sent).toBe(3));
    const keys = keysOf(api, RESEND);
    expect(new Set(keys).size).toBe(2);
    for (const key of keys) expect(key).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    expect(keys).not.toContain(keysOf(api, '/visits')[0]);
  });

  it.each([
    ['a lost reply', () => api.loseReply(RESEND), 1],
    ['a server fault', () => api.failNext(RESEND, () => json({}, 500)), 1],
    ['a refusal', () => api.failNext(RESEND, () => problem(429, 'link_resend_too_soon')), 2],
  ])('after %s the next press has the right key', async (_, fail, different) => {
    const user = await toPass();
    await screen.findByRole('button', { name: AGAIN });
    fail();
    await user.click(button(AGAIN));
    await vi.waitFor(() => expect(screen.getByRole('alert')).not.toBeEmptyDOMElement());
    await user.click(await screen.findByRole('button', { name: AGAIN }));
    await screen.findByText(en['approval.resent']);
    expect(keysOf(api, RESEND)).toHaveLength(2);
    expect(new Set(keysOf(api, RESEND)).size).toBe(different);
    expect(api.approvals[0].links_sent).toBe(2);
  });

  it.each([
    [429, 'link_resend_too_soon', true],
    [429, 'link_limit_reached', true],
    [409, 'approval_not_requested', false],
    [409, 'visit_not_open', false],
  ])('%i %s, in both languages', async (status, code, canTryAgain) => {
    const user = await toPass();
    await screen.findByRole('button', { name: AGAIN });
    api.failNext(RESEND, () => problem(status, code));
    await user.click(button(AGAIN));
    await alertInBoth(user, code);
    expect(screen.queryAllByRole('button', { name: AGAIN })).toHaveLength(canTryAgain ? 1 : 0);
  });

  it('host_not_found says that no link can be sent, not to pick another host', async () => {
    const user = await toPass();
    await screen.findByRole('button', { name: AGAIN });
    api.failNext(RESEND, () => problem(404, 'host_not_found'));
    await user.click(button(AGAIN));
    await alertInBoth(user, 'host_unavailable');
    noButton(AGAIN);
  });

  it('already decided: says so and shows the answer at once', async () => {
    const user = await toPass();
    await screen.findByRole('button', { name: AGAIN });
    answer({ state: 'approved' });
    await user.click(button(AGAIN));
    await alertInBoth(user, 'approval_already_decided');
    expect(screen.getByText('Approved')).toBeVisible();
    noButton(AGAIN);
  });

  it('revives an expired request, and the refresh starts again', async () => {
    await toPassWithTimers();
    answer({ state: 'expired' });
    await wait(5.1);
    fireEvent.click(button(AGAIN));
    await wait(0.1);
    expect(screen.getByText('Waiting for the host')).toBeVisible();
    const before = api.count(STATUS);
    await wait(5.1);
    expect(api.count(STATUS)).toBe(before + 1);
  });
});

it('the note, names and keys reach no console, URL or browser storage', async () => {
  const outside = watchOutside(api);
  answersWith({ state: 'expired', note: 'Come on Monday' });
  const user = await toPass();
  await screen.findByText('Host’s note: Come on Monday');
  api.failNext(RESEND, () => json({}, 500));
  await user.click(button(AGAIN));
  await alertText('Something went wrong.');
  const secrets = ['Come on Monday', 'Asha', 'Meera', '9876501234', ...keysOf(api, RESEND)];
  for (const secret of secrets) expect(outside()).not.toContain(secret);
});

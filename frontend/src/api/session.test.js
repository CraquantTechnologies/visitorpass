import { beforeEach, describe, expect, it, vi } from 'vitest';

import { installFakeApi, networkFailure, problem, REFRESH_KEY } from '../test/fakeApi.js';
import { hasStoredSession, onSessionEnd, sendSignedIn, signOut } from './session.js';

let api;
beforeEach(() => {
  api = installFakeApi();
});

describe('single refresh', () => {
  it('parallel callers share one refresh and all succeed', async () => {
    api.resume();
    await sendSignedIn('/me');
    api.expireAccess();
    const before = api.count('/auth/refresh');

    const replies = await Promise.all([
      sendSignedIn('/me'),
      sendSignedIn('/gates'),
      sendSignedIn('/me'),
      sendSignedIn('/gates'),
    ]);

    expect(replies).toHaveLength(4);
    expect(api.count('/auth/refresh') - before).toBe(1);
    expect(localStorage.getItem(REFRESH_KEY)).toBe(api.session.refresh);
  });

  it('parallel callers share one refresh on app start', async () => {
    api.resume();
    await Promise.all([sendSignedIn('/me'), sendSignedIn('/gates')]);
    expect(api.count('/auth/refresh')).toBe(1);
    expect(hasStoredSession()).toBe(true);
  });

  it('a 401 that arrives after another caller refreshed uses the new token', async () => {
    api.resume();
    await sendSignedIn('/me');
    api.expireAccess();
    let release;
    const held = new Promise((resolve) => {
      release = resolve;
    });
    api.failNext('/gates', () => held.then(() => problem(401, 'not_authenticated')));

    const slow = sendSignedIn('/gates');
    await sendSignedIn('/me');
    release();
    await slow;

    expect(api.count('/auth/refresh')).toBe(2); // one at the start, one here
  });

  it('takes the browser lock, so a second tab waits too', async () => {
    const request = vi.fn((_, task) => task());
    vi.stubGlobal('navigator', { locks: { request } });
    api.resume();
    await sendSignedIn('/me');
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][0]).toBe('visitorpass.refresh');
  });
});

describe('retry of the request', () => {
  it('is sent once more and no further', async () => {
    api.resume();
    await sendSignedIn('/me');
    const ended = vi.fn();
    onSessionEnd(ended);
    const refuse = () => problem(401, 'not_authenticated');
    api.failNext('/gates', refuse, refuse, refuse);

    await expect(sendSignedIn('/gates')).rejects.toMatchObject({ code: 'not_authenticated' });
    expect(api.count('/gates')).toBe(2);
    expect(ended).toHaveBeenCalledWith('not_authenticated');
  });

  it('does not happen for other 401s, which could count towards the lockout', async () => {
    api.resume();
    await sendSignedIn('/me');
    const body = { current_pin: '000000', new_pin: '111111' };
    await expect(
      sendSignedIn('/auth/change-pin', { method: 'POST', body }),
    ).rejects.toMatchObject({ code: 'invalid_credentials' });
    expect(api.count('/auth/change-pin')).toBe(1);
    expect(api.count('/auth/refresh')).toBe(1);
    expect(hasStoredSession()).toBe(true);
  });
});

describe('failed refresh', () => {
  it('ends the session when the server refuses', async () => {
    api.resume();
    api.session = null;
    const ended = vi.fn();
    onSessionEnd(ended);
    await expect(sendSignedIn('/me')).rejects.toMatchObject({ code: 'session_ended' });
    expect(ended).toHaveBeenCalledWith('session_ended');
    expect(hasStoredSession()).toBe(false);
  });

  it('retries straight away when the network drops', async () => {
    api.resume();
    api.failNext('/auth/refresh', networkFailure);
    await expect(sendSignedIn('/me')).resolves.toMatchObject({ name: 'Ravi' });
    expect(api.count('/auth/refresh')).toBe(2);
  });

  it('keeps the token when the network stays down', async () => {
    const { refresh_token: token } = api.resume();
    api.offline = true;
    await expect(sendSignedIn('/me')).rejects.toMatchObject({ code: 'network_error' });
    expect(api.count('/auth/refresh')).toBe(2);
    expect(localStorage.getItem(REFRESH_KEY)).toBe(token);
  });

  it('keeps the token when the server has a fault', async () => {
    const { refresh_token: token } = api.resume();
    api.failNext('/auth/refresh', () => new Response('oops', { status: 502 }));
    await expect(sendSignedIn('/me')).rejects.toMatchObject({ code: 'http_502' });
    expect(api.count('/auth/refresh')).toBe(1);
    expect(localStorage.getItem(REFRESH_KEY)).toBe(token);
  });
});

it('a refresh that finishes after sign-out does not bring the session back', async () => {
  api.resume();
  const pending = sendSignedIn('/me');
  localStorage.removeItem(REFRESH_KEY);
  await expect(pending).rejects.toMatchObject({ code: 'session_ended' });
  expect(hasStoredSession()).toBe(false);
});

it('sign-out clears this device even if the server cannot be reached', async () => {
  api.resume();
  api.offline = true;
  await expect(signOut()).resolves.toBe(false);
  expect(hasStoredSession()).toBe(false);
});

it('tokens travel in headers and bodies, never in the URL', async () => {
  api.resume();
  await sendSignedIn('/me');
  await signOut();
  for (const { url } of api.calls) {
    for (const token of api.issued) expect(url).not.toContain(token);
  }
});

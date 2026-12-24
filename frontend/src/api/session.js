// The signed-in session (docs/decisions/0008): the access token lives in memory only, the
// refresh token in localStorage. Refresh tokens rotate, and the server ends the whole sign-in
// when an old one is reused, so only one refresh may run at a time.
import { ApiError, NETWORK_ERROR, send } from './client.js';

const REFRESH_KEY = 'visitorpass.refresh_token';
const SESSION_OVER = new Set(['session_ended', 'device_revoked', 'not_authenticated']);

let accessToken = null;
let refreshInFlight = null;
let sessionEndHandler = null;

/** Call handler(code) when the server ends the session. Returns the unsubscribe function. */
export function onSessionEnd(handler) {
  sessionEndHandler = handler;
  return () => {
    if (sessionEndHandler === handler) sessionEndHandler = null;
  };
}

export function hasStoredSession() {
  return localStorage.getItem(REFRESH_KEY) !== null;
}

export function saveTokens(tokens) {
  accessToken = tokens.access_token;
  localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

/** After a PIN change the server sends a new access token only; the refresh token stays valid. */
export function saveAccessToken(token) {
  accessToken = token;
}

export function clearTokens() {
  accessToken = null;
  localStorage.removeItem(REFRESH_KEY);
}

function endSession(code) {
  clearTokens();
  sessionEndHandler?.(code);
}

function sendRefresh(refreshToken) {
  return send('/auth/refresh', { method: 'POST', body: { refresh_token: refreshToken } });
}

async function refreshOnce() {
  const sent = localStorage.getItem(REFRESH_KEY);
  if (sent === null) {
    endSession('session_ended');
    throw new ApiError(401, 'session_ended');
  }
  let tokens;
  try {
    tokens = await sendRefresh(sent).catch((error) => {
      // The reply may have been lost after the server rotated the token. The old token works
      // again for only 30 seconds, so retry straight away.
      if (error.code === NETWORK_ERROR) return sendRefresh(sent);
      throw error;
    });
  } catch (error) {
    // Only a refusal ends the session. After a network or server fault the token is kept.
    if (error.status === 401 || error.status === 422) endSession(error.code);
    throw error;
  }
  if (localStorage.getItem(REFRESH_KEY) !== sent) {
    // Signed out while the refresh was running: do not bring the session back.
    throw new ApiError(401, 'session_ended');
  }
  saveTokens(tokens);
}

/** Refresh the tokens. Callers that arrive while a refresh is running share its promise. */
export function refreshSession() {
  if (refreshInFlight === null) {
    // The browser lock covers a second tab, which has its own copy of this module.
    const refresh = navigator.locks
      ? navigator.locks.request('visitorpass.refresh', refreshOnce)
      : refreshOnce();
    refreshInFlight = refresh.finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

/** Send a request as the signed-in guard, refreshing the access token at most once. */
export async function sendSignedIn(path, options) {
  if (accessToken === null) await refreshSession();
  const used = accessToken;
  try {
    return await send(path, { ...options, token: used });
  } catch (error) {
    // Only this code means the access token ran out. Other 401s, such as a wrong current PIN,
    // must not be sent twice: the second try would count towards the lockout.
    if (error.code !== 'not_authenticated') throw endIfOver(error);
  }
  // Another caller may have refreshed while this request was on its way.
  if (accessToken === used) await refreshSession();
  try {
    return await send(path, { ...options, token: accessToken });
  } catch (error) {
    throw endIfOver(error);
  }
}

function endIfOver(error) {
  if (SESSION_OVER.has(error.code)) endSession(error.code);
  return error;
}

/**
 * Sign out on the server, which also ends the shift, and always on this device.
 * Returns false if the server could not confirm it.
 */
export async function signOut() {
  let confirmed = true;
  try {
    await sendSignedIn('/auth/logout', { method: 'POST' });
  } catch (error) {
    confirmed = SESSION_OVER.has(error.code);
  }
  clearTokens();
  return confirmed;
}

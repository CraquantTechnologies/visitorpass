// One request to the API. Tokens, refresh and retry are in session.js.
// Never log here, and never put a request's body or token in an error.
const BASE_URL = '/api/v1';
const TIMEOUT_MS = 10_000;

export const NETWORK_ERROR = 'network_error';

export class ApiError extends Error {
  constructor(status, code) {
    super(`API request failed (${status})`);
    this.name = 'ApiError';
    this.status = status; // 0 when no usable reply arrived
    this.code = code; // stable code from the API, used to pick the translated message
  }
}

export function errorCode(error) {
  return error instanceof ApiError ? error.code : 'unknown';
}

export async function send(path, { method = 'GET', body, token, timeoutMs = TIMEOUT_MS } = {}) {
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
      // A weak connection can hang for minutes; the guard needs an answer sooner.
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    throw new ApiError(0, NETWORK_ERROR);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, problem?.code ?? `http_${response.status}`);
  }
  if (response.status === 204) return null;
  try {
    return await response.json();
  } catch {
    // The reply was cut off, or came from a Wi-Fi login page instead of the API.
    throw new ApiError(0, NETWORK_ERROR);
  }
}

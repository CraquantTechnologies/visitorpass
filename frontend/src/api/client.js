// One request to the API. Tokens, refresh and retry are in session.js.
// Never log here, and never put a request's body or token in an error.
const BASE_URL = '/api/v1';
const TIMEOUT_MS = 10_000;

export const NETWORK_ERROR = 'network_error';

export class ApiError extends Error {
  constructor(status, code, details = {}) {
    super(`API request failed (${status})`);
    this.name = 'ApiError';
    this.status = status; // 0 when no usable reply arrived
    this.code = code; // stable code from the API, used to pick the translated message
    this.details = details; // what else the reply said, such as since when. Never log it.
  }
}

export function errorCode(error) {
  return error instanceof ApiError ? error.code : 'unknown';
}

/** What a problem reply holds besides its own standard fields. */
function detailsOf(problem) {
  const standard = new Set(['type', 'status', 'code']);
  return Object.fromEntries(Object.entries(problem ?? {}).filter(([name]) => !standard.has(name)));
}

/**
 * body is sent as JSON, or as a form upload if it is FormData. The reply is read as JSON, or as a
 * file with reply: 'file'.
 */
export async function send(
  path,
  { method = 'GET', body, token, headers: extra, timeoutMs = TIMEOUT_MS, reply = 'json' } = {},
) {
  const headers = { ...extra };
  // For a form the browser sets the type itself, because it holds the boundary between parts.
  const isJson = body !== undefined && !(body instanceof FormData);
  if (isJson) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method,
      headers,
      body: isJson ? JSON.stringify(body) : body,
      cache: 'no-store',
      // A weak connection can hang for minutes; the guard needs an answer sooner.
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    throw new ApiError(0, NETWORK_ERROR);
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    const code = problem?.code ?? `http_${response.status}`;
    throw new ApiError(response.status, code, detailsOf(problem));
  }
  if (response.status === 204) return null;
  try {
    return await (reply === 'file' ? response.blob() : response.json());
  } catch {
    // The reply was cut off, or came from a Wi-Fi login page instead of the API.
    throw new ApiError(0, NETWORK_ERROR);
  }
}

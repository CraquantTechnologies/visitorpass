// Stub. Sign-in tokens, refresh and Idempotency-Key are added with the slices that need them.
const BASE_URL = '/api/v1';

export class ApiError extends Error {
  constructor(status, code) {
    super(`API request failed (${status})`);
    this.name = 'ApiError';
    this.status = status;
    this.code = code; // stable code from the API, used to pick the translated message
  }
}

export async function apiRequest(path, { method = 'GET', body } = {}) {
  const response = await fetch(`${BASE_URL}${path}`, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(response.status, problem?.code);
  }
  return response.status === 204 ? null : response.json();
}

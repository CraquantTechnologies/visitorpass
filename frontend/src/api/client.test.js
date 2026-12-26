import { expect, it, vi } from 'vitest';

import { ApiError, send } from './client.js';

const reply = (body, init) => vi.stubGlobal('fetch', vi.fn(async () => new Response(body, init)));

it('an error holds what else the problem reply says', async () => {
  const problem = { type: 'about:blank', status: 409, code: 'already_checked_in' };
  const more = { visit_id: 'v1', since: '2026-12-23T07:15:00Z', gate_name: 'Main gate' };
  reply(JSON.stringify({ ...problem, ...more }), { status: 409 });
  const error = await send('/visits', { method: 'POST', body: {} }).catch((caught) => caught);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 409, code: 'already_checked_in', details: more });
  expect(error.message).not.toContain('Main gate');
});

it('an error without a usable body has no details', async () => {
  reply('<html>', { status: 502 });
  await expect(send('/me')).rejects.toMatchObject({ code: 'http_502', details: {} });
});

it('reads a file, and still reads a refusal as JSON', async () => {
  const headers = { 'Content-Type': 'image/jpeg' };
  reply(new Uint8Array([255, 216, 255]), { headers });
  const file = await send('/visits/v1/photo', { reply: 'file', token: 't' });
  expect([file.type, file.size]).toEqual(['image/jpeg', 3]);
  expect(fetch.mock.calls[0][1].headers.Authorization).toBe('Bearer t');

  reply(JSON.stringify({ code: 'visit_not_found' }), { status: 404 });
  await expect(send('/visits/v1/photo', { reply: 'file' })).rejects.toMatchObject({
    code: 'visit_not_found',
  });
});

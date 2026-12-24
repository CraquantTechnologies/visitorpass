import { vi } from 'vitest';

export const GUARD = { tenant: 'acme', user: 'g1', pin: '482915', otp: '730264', name: 'Ravi' };
export const BACKUP_CODE = 'K7M2-9QXD-4F';
export const REFRESH_KEY = 'visitorpass.refresh_token';

const GATES = [
  { id: 'gate-back', name: 'Back gate' },
  { id: 'gate-main', name: 'Main gate' },
];

/**
 * An in-memory stand-in for the backend, behind fetch. It keeps the rules the app depends on:
 * refresh tokens rotate, and using an old one ends the sign-in.
 */
export function installFakeApi() {
  const api = {
    calls: [], // { path, body, token } of every request
    otpStatus: 'sent',
    mustChangePin: false,
    pin: GUARD.pin,
    gates: GATES,
    shift: null,
    session: null, // { access, refresh }: the current tokens
    issued: [], // every token handed out
    overrides: {}, // path -> () => Response | Error, used once
    offline: false,

    count: (path) => api.calls.filter((call) => call.path === path).length,
    failNext: (path, ...replies) => {
      api.overrides[path] = replies;
    },
    /** A session as if the guard had signed in earlier; only the refresh token is stored. */
    resume: () => {
      const tokens = issue();
      localStorage.setItem(REFRESH_KEY, tokens.refresh_token);
      return tokens;
    },
    expireAccess: () => {
      api.session.access = null;
    },
  };

  let serial = 0;
  function newToken(kind) {
    serial += 1;
    const token = `secret-${kind}-token-${serial}`;
    api.issued.push(token);
    return token;
  }

  function issue() {
    api.session = { access: newToken('access'), refresh: newToken('refresh') };
    return {
      access_token: api.session.access,
      refresh_token: api.session.refresh,
      token_type: 'bearer',
      session_ends_at: '2026-12-23T18:00:00Z',
      must_change_pin: api.mustChangePin,
    };
  }

  const open = {
    '/auth/login': (body) => {
      const known = body.tenant_code === GUARD.tenant && body.user_code === GUARD.user;
      if (!known || body.pin !== api.pin) return problem(401, 'invalid_credentials');
      return json({ pending_token: newToken('pending'), otp: api.otpStatus });
    },
    '/auth/otp/verify': (body) => {
      if (body.otp !== undefined && body.otp !== GUARD.otp) return problem(401, 'otp_invalid');
      if (body.backup_code !== undefined && body.backup_code !== BACKUP_CODE) {
        return problem(401, 'backup_code_invalid');
      }
      return json(issue());
    },
    '/auth/refresh': (body) => {
      if (api.session?.refresh !== body.refresh_token) {
        api.session = null;
        return problem(401, 'session_ended');
      }
      return json(issue());
    },
  };

  const signedIn = {
    '/me': () => json({ name: GUARD.name, shift: api.shift }),
    '/gates': () => json(api.gates),
    '/shifts/start': (body) => {
      const gate = api.gates.find((item) => item.id === body.gate_id);
      if (!gate) return problem(404, 'gate_not_found');
      api.shift = {
        id: 'shift-1',
        gate_id: gate.id,
        gate_name: gate.name,
        started_at: '2026-12-23T06:30:00Z',
      };
      return json({ ...api.shift, ended_at: null, ended_how: null });
    },
    '/auth/logout': () => {
      api.session = null;
      api.shift = null;
      return new Response(null, { status: 204 });
    },
    '/auth/change-pin': (body) => {
      if (body.current_pin !== api.pin) return problem(401, 'invalid_credentials');
      if (body.new_pin === api.pin) return problem(400, 'pin_unchanged');
      api.pin = body.new_pin;
      api.mustChangePin = false;
      api.session.access = newToken('access');
      return json({ access_token: api.session.access, token_type: 'bearer' });
    },
  };
  const allowedBeforePinChange = ['/auth/logout', '/auth/change-pin'];

  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options = {}) => {
      const path = url.replace('/api/v1', '');
      const body = options.body ? JSON.parse(options.body) : undefined;
      const token = options.headers?.Authorization?.replace('Bearer ', '');
      api.calls.push({ path, url, body, token });
      await Promise.resolve();

      if (api.offline) throw new TypeError('Failed to fetch');
      const override = api.overrides[path]?.shift();
      if (override) {
        const reply = override();
        if (reply instanceof Error) throw reply;
        return reply;
      }
      if (open[path]) return open[path](body);
      if (!token || token !== api.session?.access) return problem(401, 'not_authenticated');
      if (api.mustChangePin && !allowedBeforePinChange.includes(path)) {
        return problem(403, 'pin_change_required');
      }
      return signedIn[path](body);
    }),
  );
  return api;
}

export function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

export function problem(status, code) {
  return json({ type: 'about:blank', status, code }, status);
}

export const networkFailure = () => new TypeError('Failed to fetch');

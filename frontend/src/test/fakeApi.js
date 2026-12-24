import { vi } from 'vitest';

export const GUARD = { tenant: 'acme', user: 'g1', pin: '482915', otp: '730264', name: 'Ravi' };
export const BACKUP_CODE = 'K7M2-9QXD-4F';
export const REFRESH_KEY = 'visitorpass.refresh_token';

const GATES = [
  { id: 'gate-back', name: 'Back gate' },
  { id: 'gate-main', name: 'Main gate' },
];
export const VISITOR_OTP = '615243';

/**
 * An in-memory stand-in for the backend, behind fetch. It keeps the rules the app depends on:
 * refresh tokens rotate, and using an old one ends the sign-in.
 */
export function installFakeApi() {
  const api = {
    calls: [], // { path, body, token, headers } of every request
    otpStatus: 'sent',
    mustChangePin: false,
    pin: GUARD.pin,
    gates: GATES,
    shift: null,
    session: null, // { access, refresh }: the current tokens
    issued: [], // every token handed out
    overrides: {}, // path -> () => Response | Error, used once
    offline: false,
    otpRequired: false, // the client's OTP policy at check-in
    visitors: [], // profiles the lookup finds
    visits: new Map(), // Idempotency-Key -> { sent, visit }

    count: (path) => api.calls.filter((call) => call.path === path).length,
    failNext: (path, ...replies) => {
      api.overrides[path] = replies;
    },
    /** The server does the work, but the reply never arrives. */
    loseReply: (path) => {
      lost.add(path);
    },
    bodies: (path) => api.calls.filter((call) => call.path === path).map((call) => call.body),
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

  const lost = new Set();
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
  /** A refusal if the client wants an OTP and this token is not a live one. */
  function checkOtp(token) {
    if (!api.otpRequired) return null;
    if (!token) return problem(403, 'otp_required');
    return visitorTokens.has(token) ? null : problem(403, 'otp_token_invalid');
  }
  const visitorTokens = new Set();
  function visitorToken(overridden) {
    const token = newToken('visitor');
    visitorTokens.add(token);
    return json({ otp_token: token, overridden });
  }

  Object.assign(signedIn, {
    '/visitors/lookup': (body) => checkOtp(body.otp_token) ?? json({ visitors: api.visitors }),
    '/otp/send': () => json({ otp: 'sent' }),
    '/otp/verify': (body) =>
      body.otp === VISITOR_OTP ? visitorToken(false) : problem(400, 'visitor_otp_invalid'),
    '/otp/override': () =>
      api.otpRequired ? visitorToken(true) : problem(409, 'otp_not_required'),
    '/photos': () =>
      json({ photo_token: newToken('photo'), expires_at: '2026-12-23T08:00:00Z' }, 201),
    '/visits': (body, headers) => {
      const key = headers['Idempotency-Key'];
      const sent = JSON.stringify(body);
      const known = api.visits.get(key);
      if (known) {
        return known.sent === sent
          ? json(known.visit, 201)
          : problem(409, 'idempotency_key_reused');
      }
      if (api.shift === null) return problem(409, 'no_open_shift');
      const refusal = checkOtp(body.otp_token);
      if (refusal) return refusal;
      visitorTokens.delete(body.otp_token);
      const visit = {
        id: `visit-${api.visits.size + 1}`,
        status: 'checked_in',
        gate_id: api.shift.gate_id,
        check_in_at: '2026-12-23T07:15:00Z',
      };
      api.visits.set(key, { sent, visit });
      return json(visit, 201);
    },
  });
  const allowedBeforePinChange = ['/auth/logout', '/auth/change-pin'];

  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options = {}) => {
      const path = url.replace('/api/v1', '');
      const isForm = options.body instanceof FormData;
      const body = options.body && !isForm ? JSON.parse(options.body) : options.body;
      const token = options.headers?.Authorization?.replace('Bearer ', '');
      api.calls.push({ path, url, body, token, headers: options.headers });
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
      const reply = signedIn[path](body, options.headers);
      if (lost.delete(path)) throw new TypeError('Failed to fetch');
      return reply;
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

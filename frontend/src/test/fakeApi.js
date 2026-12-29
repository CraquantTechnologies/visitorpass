import { vi } from 'vitest';

import { fakeAdminApi } from './fakeAdminApi.js';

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
    calls: [], // { path, query, body, token, headers } of every request
    otpStatus: 'sent',
    mustChangePin: false,
    pin: GUARD.pin,
    gates: GATES,
    shift: null,
    session: null, // { access, refresh }: the current tokens
    issued: [], // every token handed out
    overrides: {}, // path -> () => Response | Error, used once
    offline: false,
    over: false, // the session was ended from outside, such as by an admin
    otpRequired: false, // the client's OTP policy at check-in
    visitors: [], // profiles the lookup finds
    visits: new Map(), // Idempotency-Key -> { sent, visit }
    otpRequiredOut: false, // the policy at check-out
    inside: [], // open visits as the on-site list shows them, plus mobile and host_name
    closed: new Map(), // Idempotency-Key -> { sent, reply } of check-outs and force-outs

    hosts: [], // { id, name, department }, by name
    approvals: [], // requests to hosts as the list shows them, the newest first
    resent: new Map(), // Idempotency-Key -> reply of a resend

    hostLinks: new Map(), // token of a link in an SMS -> { view, answer }
    admin: null, // sign-in of an admin, see fakeAdminApi.js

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

  api.admin = fakeAdminApi({ newToken, json, problem });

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
      if (api.over || api.session?.refresh !== body.refresh_token) {
        api.session = null;
        return problem(401, 'session_ended');
      }
      return json(issue());
    },
  };

  // The host's page. These two need no session, so they also handle loseReply themselves.
  function hostLink(path, answer) {
    open[path] = (body) => {
      const link = api.hostLinks.get(body.token);
      if (!link) return problem(404, 'link_not_found');
      if (link.answer) return problem(409, 'link_used', link.answer);
      const reply = answer(link, body);
      if (lost.delete(path)) throw new TypeError('Failed to fetch');
      return reply;
    };
  }
  const DECIDED = { approve: 'approved', approve_from: 'approved_from', reject: 'rejected' };
  hostLink('/approval-link/view', (link) => json(link.view));
  hostLink('/approval-link/decide', (link, { decision, approve_from = null }) => {
    const decided_at = '2026-12-23T07:20:00Z';
    link.answer = { state: DECIDED[decision], approve_from, decided_at };
    return json(link.answer);
  });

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
  function checkOtp(token, purpose = 'check_in') {
    if (!(purpose === 'check_in' ? api.otpRequired : api.otpRequiredOut)) return null;
    if (!token) return problem(403, 'otp_required');
    return visitorTokens.get(token)?.purpose === purpose ? null : problem(403, 'otp_token_invalid');
  }
  const visitorTokens = new Map(); // token -> { purpose, overridden }
  function visitorToken(overridden, purpose = 'check_in') {
    const token = newToken('visitor');
    visitorTokens.set(token, { purpose, overridden });
    return json({ otp_token: token, overridden });
  }

  Object.assign(signedIn, {
    '/visitors/lookup': (body) => checkOtp(body.otp_token) ?? json({ visitors: api.visitors }),
    '/otp/send': (body) =>
      body.purpose === 'check_out' && atMobile(body.mobile).length === 0
        ? problem(404, 'no_open_visit')
        : json({ otp: 'sent' }),
    '/otp/verify': (body) =>
      body.otp === VISITOR_OTP ? visitorToken(false, body.purpose) : problem(400, 'visitor_otp_invalid'),
    '/otp/override': (body) =>
      (body.purpose === 'check_out' ? api.otpRequiredOut : api.otpRequired)
        ? visitorToken(true, body.purpose)
        : problem(409, 'otp_not_required'),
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
      const host = api.hosts.find((item) => item.id === body.host_id);
      if (body.host_id && !host) return problem(404, 'host_not_found');
      const name = body.visitor_name.toLowerCase();
      const same = atMobile(body.mobile).find((v) => v.visitor_name.toLowerCase() === name);
      if (same) {
        const { visit_id, check_in_at: since, gate_name } = same;
        return problem(409, 'already_checked_in', { visit_id, since, gate_name });
      }
      visitorTokens.delete(body.otp_token);
      const visit = {
        id: `visit-${api.visits.size + 1}`,
        status: 'checked_in',
        gate_id: api.shift.gate_id,
        check_in_at: '2026-12-23T07:15:00Z',
      };
      api.visits.set(key, { sent, visit });
      if (host) {
        const { id: host_id, name: host_name } = host;
        const { visitor_name, visitor_company } = body;
        const changes = { host_id, host_name, visitor_name, visitor_company };
        api.approvals.unshift(approvalOf(visit.id, changes));
      }
      return json(visit, 201);
    },
  });
  const last10 = (mobile) => mobile.replace(/\D/g, '').slice(-10);
  const atMobile = (mobile) => api.inside.filter((v) => last10(v.mobile) === last10(mobile));

  /** Close an open visit once. check(visit) may refuse. */
  function close(id, method, body, headers, check) {
    const key = headers['Idempotency-Key'];
    const sent = JSON.stringify([id, method, body]);
    const known = api.closed.get(key);
    if (known) {
      return known.sent === sent ? json(known.reply) : problem(409, 'idempotency_key_reused');
    }
    if (api.shift === null) return problem(409, 'no_open_shift');
    const visit = api.inside.find((item) => item.visit_id === id);
    if (!visit) return problem(409, 'visit_not_open');
    const refusal = check?.(visit);
    if (refusal) return refusal;
    api.inside = api.inside.filter((item) => item !== visit);
    const reply = {
      id,
      status: 'checked_out',
      check_out_at: '2026-12-23T09:45:00Z',
      check_out_gate_id: api.shift.gate_id,
      check_out_method: method,
    };
    api.closed.set(key, { sent, reply });
    return json(reply);
  }

  const card = ({ mobile, ...visit }) => visit; // eslint-disable-line no-unused-vars

  Object.assign(signedIn, {
    '/checkout/lookup': (body) => {
      const visits = atMobile(body.mobile);
      if (visits.length === 0) return problem(404, 'no_open_visit');
      return checkOtp(body.otp_token, 'check_out') ?? json({ visits: visits.map(card) });
    },
    // The cursor is the place in the list, which is enough here.
    '/visits/on-site': (_, __, query) => {
      const start = Number(query.get('cursor') ?? 0);
      const end = start + Number(query.get('limit'));
      return json({
        visits: api.inside.slice(start, end).map(card),
        next_cursor: end < api.inside.length ? String(end) : null,
        total: api.inside.length,
      });
    },
  });
  Object.assign(signedIn, {
    '/hosts/search': (body) => {
      const found = api.hosts.filter((host) =>
        host.name.toLowerCase().includes(body.search.toLowerCase()),
      );
      const start = found.findIndex((host) => host.id === body.cursor) + 1;
      const hosts = found.slice(start, start + body.limit);
      const more = start + body.limit < found.length;
      return json({ hosts, next_cursor: more ? hosts.at(-1).id : null });
    },
    '/visits/approvals': (_, __, query) => {
      const found = api.approvals.filter((line) => line.state === query.get('state'));
      const start = Number(query.get('cursor') ?? 0);
      const end = start + Number(query.get('limit'));
      return json({
        approvals: found.slice(start, end),
        next_cursor: end < found.length ? String(end) : null,
      });
    },
  });
  const onVisit = {
    approval: (id) => {
      const found = api.approvals.find((line) => line.visit_id === id);
      return json(found ?? { visit_id: id, state: 'none', note: null, sms_status: null });
    },
    'resend-link': (id, _, headers) => {
      const key = headers['Idempotency-Key'];
      if (api.resent.has(key)) return json(api.resent.get(key));
      const found = api.approvals.find((line) => line.visit_id === id);
      if (!found) return problem(409, 'approval_not_requested');
      if (!['pending', 'expired'].includes(found.state)) {
        return problem(409, 'approval_already_decided');
      }
      Object.assign(found, { state: 'pending', links_sent: found.links_sent + 1 });
      const { visit_id, state, expires_at, links_sent } = found;
      api.resent.set(key, { visit_id, state, expires_at, links_sent });
      return json(api.resent.get(key));
    },
    photo: (id) =>
      api.inside.some((visit) => visit.visit_id === id)
        ? new Response(new Uint8Array([255, 216, 255]), {
            headers: { 'Content-Type': 'image/jpeg' },
          })
        : problem(404, 'visit_not_found'),
    'check-out': (id, body, headers) =>
      close(id, 'mobile_lookup', body, headers, () => {
        const refusal = checkOtp(body.otp_token, 'check_out');
        const overridden = api.otpRequiredOut && visitorTokens.get(body.otp_token)?.overridden;
        return refusal ?? (overridden && !body.photo_token ? problem(409, 'photo_required') : null);
      }),
    'force-out': (id, body, headers) => close(id, 'force_out', body, headers),
  };
  function handle(path, body, headers, query) {
    const [, id, action] = path.match(/^\/visits\/([^/]+)\/([^/]+)$/) ?? [];
    return id ? onVisit[action](id, body, headers) : signedIn[path](body, headers, query);
  }
  const allowedBeforePinChange = ['/auth/logout', '/auth/change-pin'];

  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options = {}) => {
      const { pathname, searchParams: query } = new URL(url, 'http://app.test');
      const path = pathname.replace('/api/v1', '');
      const isForm = options.body instanceof FormData;
      const body = options.body && !isForm ? JSON.parse(options.body) : options.body;
      const token = options.headers?.Authorization?.replace('Bearer ', '');
      const { method = 'GET', headers } = options;
      api.calls.push({ path, method, url, query, body, token, headers });
      await Promise.resolve();

      if (api.offline) throw new TypeError('Failed to fetch');
      const override = api.overrides[path]?.shift();
      if (override) {
        const reply = override();
        if (reply instanceof Error) throw reply;
        return reply;
      }
      if (path.startsWith('/admin/')) {
        const reply = api.admin.reply(path, body, token, query, method, headers);
        if (lost.delete(path)) throw new TypeError('Failed to fetch');
        return reply;
      }
      if (open[path]) return open[path](body);
      if (api.over && path !== '/auth/logout') return problem(401, 'session_ended');
      if (!token || token !== api.session?.access) return problem(401, 'not_authenticated');
      if (api.mustChangePin && !allowedBeforePinChange.includes(path)) {
        return problem(403, 'pin_change_required');
      }
      const reply = handle(path, body, options.headers, query);
      if (lost.delete(path)) throw new TypeError('Failed to fetch');
      return reply;
    }),
  );
  return api;
}

export function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

export function problem(status, code, details = {}) {
  return json({ type: 'about:blank', status, code, ...details }, status);
}

export const networkFailure = () => new TypeError('Failed to fetch');

/** An open visit for api.inside. */
export const openVisit = (id, changes = {}) => ({
  visit_id: id,
  visitor_name: 'Meera Nair',
  visitor_company: 'Nair Tools',
  visitor_type: 'vendor',
  gate_name: 'Back gate',
  check_in_at: '2026-12-23T07:15:00Z',
  host_name: null,
  mobile: '9876501234',
  ...changes,
});

/** A request to a host for api.approvals. */
export const approvalOf = (visitId, changes = {}) => ({
  visit_id: visitId,
  state: 'pending',
  host_id: 'host-1',
  host_name: 'Asha Rao',
  approve_from: null,
  note: null,
  decided_at: null,
  expires_at: '2026-12-23T07:45:00Z',
  links_sent: 1,
  last_sent_at: '2026-12-23T07:15:00Z',
  sms_status: 'sent',
  visitor_name: 'Meera Nair',
  visitor_company: 'Nair Tools',
  gate_name: 'Main gate',
  requested_at: '2026-12-23T07:15:00Z',
  ...changes,
});

export const SHIFT = {
  id: 'shift-1',
  gate_id: 'gate-main',
  gate_name: 'Main gate',
  started_at: '2026-12-23T06:30:00Z',
};

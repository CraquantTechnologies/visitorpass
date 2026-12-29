// What the admin's screens find in the fake API.
import { ANSWERS, REASONS } from '../admin/filters.js';

export const NORTH = 'site-north';
export const SOUTH = 'site-south';

const GUARD = { actor_type: 'guard', actor_name: 'Ravi' };

export const choices = () => ({
  sites: [
    { id: NORTH, name: 'North plant', active: true },
    { id: SOUTH, name: 'South plant', active: false },
  ],
  gates: [
    { id: 'gate-n1', name: 'Main gate', active: true, site_id: NORTH },
    { id: 'gate-s1', name: 'Dock gate', active: false, site_id: SOUTH },
  ],
  utc_offset_minutes: 330,
});

/** The client's settings as the server sends them. */
export const settings = () => ({
  otp_at_check_in: { value: false, default: false, minimum: null, maximum: null },
  otp_at_check_out: { value: false, default: false, minimum: null, maximum: null },
  allowed_country_codes: { value: ['+91'], default: ['+91'], minimum: 1, maximum: 10 },
  approval_expiry_minutes: { value: 30, default: 30, minimum: 5, maximum: 1440 },
  guard_session_hours: { value: 6, default: 6, minimum: 1, maximum: 12 },
});

/** A host as the server keeps it. The replies leave out the mobile, but for its last 4 digits. */
export function fakeHost(id, changes = {}) {
  return {
    id,
    name: 'Asha Rao',
    department: null,
    email: null,
    active: true,
    site_id: null, // every site
    mobile: '+919812345678',
    ...changes,
  };
}

export const HOSTS = [
  fakeHost('host-1', { department: 'Stores', email: 'asha@example.com' }),
  fakeHost('host-2', {
    name: 'Ashok Jain',
    active: false,
    site_id: SOUTH,
    mobile: '+919812340000',
  }),
];

/** A guard as the server keeps it. shift, locked and mustChange are for the guard's own page. */
export function fakeGuard(id, changes = {}) {
  return {
    id,
    user_code: id,
    name: 'Ravi',
    active: true,
    site_id: NORTH,
    mobile: '+919876512345',
    must_change_pin: false,
    locked_until: null,
    shift: null,
    ...changes,
  };
}

export const GUARDS = [
  fakeGuard('user-g1', { user_code: 'ravi' }),
  fakeGuard('user-g2', { user_code: 'sunita-1', name: 'Sunita', mobile: '+919876500000' }),
  fakeGuard('user-g3', {
    user_code: 'imran',
    name: 'Imran',
    active: false,
    site_id: SOUTH,
    mobile: '+919876511111',
  }),
];

/** A guard on a phone. The API adds the guard's name, code and site. */
export const fakeDevice = (id, userId, phone, changes = {}) => ({
  id,
  device_uid: `${phone}-0000-4000-8000-000000000000`,
  user_id: userId,
  created_at: '2026-12-20T04:30:00Z',
  last_seen_at: '2026-12-28T03:30:00Z',
  revoked_at: null,
  ...changes,
});

const NOT_REQUIRED = {
  status: 'not_required',
  verified_at: null,
  override_reason: null,
  override_note: null,
};

/** One visit as GET /admin/visits/{id} shows it. The list and the filters use parts of it. */
export const adminVisit = (id, changes = {}) => ({
  visit_id: id,
  visitor_name: 'Meera Nair',
  visitor_company: 'Nair Tools',
  mobile_last4: (changes.mobile ?? '+919876501234').slice(-4),
  visitor_type: 'vendor',
  site_name: 'North plant',
  gate_name: 'Main gate',
  host_name: null,
  approval_state: 'none',
  status: 'inside',
  check_in_at: '2026-12-28T04:30:00Z',
  check_out_at: null,
  overridden: false,
  closed_by_admin: false,
  mobile: '+919876501234',
  purpose: 'Quarterly service',
  id_type: null,
  id_last4: null,
  consent_version: 'v1',
  consent_at: '2026-12-28T04:29:00Z',
  entry_guard: 'Ravi',
  exit_guard: null,
  closing_admin: null,
  exit_gate_name: null,
  otp_entry: NOT_REQUIRED,
  otp_exit: null,
  force_out_reason: null,
  force_out_note: null,
  approval: null,
  has_exit_photo: false,
  timeline: [
    { seq: 1, occurred_at: '2026-12-28T04:30:00Z', ...GUARD, action: 'visit.created', payload: {} },
    {
      seq: 2,
      occurred_at: '2026-12-28T04:30:00Z',
      ...GUARD,
      action: 'visit.checked_in',
      payload: {},
    },
  ],
  ...changes,
});

export const dashboard = (changes = {}) => ({
  day: '2026-12-28',
  as_of: '2026-12-28T04:30:00Z',
  visits_today: 1240,
  inside_now: 31,
  check_outs_today: 22,
  forced_outs_today: 3,
  pending_approvals: 4,
  overrides_today: 5,
  by_hour: Array.from({ length: 24 }, (_, hour) => ({ 8: 1000, 9: 240 })[hour] ?? 0),
  ...changes,
});

/** A line of the report on approvals. */
export const askedLine = (id, changes = {}) => ({
  visit_id: id,
  requested_at: '2026-12-28T04:00:00Z',
  site_name: 'North plant',
  host_name: 'Asha Rao',
  guard_name: 'Ravi',
  state: 'pending',
  decided_at: null,
  minutes_to_answer: null,
  ...changes,
});

/** A line of the report on overrides. */
export const overrideLine = (id, changes = {}) => ({
  visit_id: id,
  at: '2026-12-28T04:00:00Z',
  which: 'entry',
  site_name: 'North plant',
  guard_name: 'Ravi',
  reason: 'sms_not_received',
  note: 'Waited five minutes',
  has_photo: true,
  ...changes,
});

/** A line of the audit trail. */
export const auditEvent = (seq, changes = {}) => ({
  seq,
  occurred_at: '2026-12-28T04:00:00Z',
  site_name: 'North plant',
  ...GUARD,
  action: 'visit.checked_in',
  entity_type: 'visit',
  entity_id: 'visit-1',
  payload: { method: 'mobile_lookup' },
  ...changes,
});

const LINE = [
  'visit_id',
  'visitor_name',
  'visitor_company',
  'mobile_last4',
  'visitor_type',
  'site_name',
  'gate_name',
  'host_name',
  'approval_state',
  'status',
  'check_in_at',
  'check_out_at',
  'overridden',
  'closed_by_admin',
];

/** The signed-in admin's part of the fake API. admin.visits holds adminVisit()s, the newest first. */
export function fakeRegister(admin, { json, problem }) {
  Object.assign(admin, {
    choices: choices(),
    settings: settings(),
    hosts: HOSTS.map((host) => ({ ...host })),
    guards: GUARDS.map((guard) => ({ ...guard })),
    devices: [], // fakeDevice()s
    codesMade: [], // every temporary PIN and backup code
    visits: [],
    forcedOut: new Map(), // Idempotency-Key -> { sent, reply }
    looks: [], // every audited look: 'visit <id>', 'entry <id>', 'exit <id>' or 'export'
    dashboard: dashboard(),
    asked: [], // askedLine()s, the newest first
    overridden: [], // overrideLine()s, the newest first
    events: [], // auditEvent()s, the newest first
    chain: { length: 12, step: 5, broken: null }, // broken: { seq, problem }
  });
  const indianDay = (iso) =>
    new Date(Date.parse(iso) + 330 * 60_000).toISOString().slice(0, 10);

  function find(body) {
    const { sites, gates } = admin.choices;
    const name = (list, id) => list.find((item) => item.id === id)?.name ?? null;
    const search = body.search?.toLowerCase();
    const digits = search?.replace(/\D/g, '') ?? '';
    if (!body.date_from && digits.length < 10) return null;
    const matches = (visit) =>
      digits.length >= 10
        ? visit.mobile.endsWith(digits.slice(-10))
        : /^\d{4}$/.test(search)
          ? visit.mobile_last4 === search
          : `${visit.visitor_name}\n${visit.visitor_company}`.toLowerCase().includes(search);
    return admin.visits.filter(
      (visit) =>
        (!body.date_from ||
          (indianDay(visit.check_in_at) >= body.date_from &&
            indianDay(visit.check_in_at) <= body.date_to)) &&
        (!body.site_id || visit.site_name === name(sites, body.site_id)) &&
        (!body.gate_id || visit.gate_name === name(gates, body.gate_id)) &&
        (!body.status || visit.status === body.status) &&
        (!body.visitor_type || visit.visitor_type === body.visitor_type) &&
        (!body.host_id || visit.host_name === name(admin.hosts, body.host_id)) &&
        (!body.approval || visit.approval_state === body.approval) &&
        (!search || matches(visit)),
    );
  }

  /** A page of rows. The cursor is the place in the list, which is enough here. */
  function page(rows, { cursor, limit }) {
    const start = Number(cursor ?? 0);
    const end = start + Number(limit);
    return { rows: rows.slice(start, end), next_cursor: end < rows.length ? String(end) : null };
  }

  function report(lines, name, values) {
    return (_, query) => {
      const params = Object.fromEntries(query);
      const inside = lines().filter(
        ({ site_name: site }) =>
          !params.site_id ||
          site === admin.choices.sites.find(({ id }) => id === params.site_id).name,
      );
      const counts = Object.fromEntries(
        values.map((value) => [value, inside.filter((line) => line[name] === value).length]),
      );
      const wanted = inside.filter((line) => !params[name] || line[name] === params[name]);
      return json({ ...page(wanted, params), counts: params.cursor ? null : counts });
    };
  }

  const eventsOf = (body) =>
    admin.events.filter(
      (event) =>
        (!body.action || event.action === body.action) &&
        (!body.entity_type || event.entity_type === body.entity_type) &&
        (!body.search ||
          event.entity_id === body.search ||
          event.actor_name?.toLowerCase().includes(body.search.toLowerCase())),
    );

  const shownHost = ({ mobile, ...host }) => ({ ...host, mobile_last4: mobile?.slice(-4) ?? null });

  /** Closes an open visit once for each key, as the server does it. */
  function forceOut(id, body, headers) {
    const key = headers['Idempotency-Key'];
    if (!key) return problem(422, 'validation_error');
    if (!body.note?.trim()) return problem(422, 'note_required');
    if (body.note.length > 500) return problem(422, 'validation_error');
    const sent = JSON.stringify([id, body]);
    const known = admin.forcedOut.get(key);
    if (known) {
      return known.sent === sent ? json(known.reply) : problem(409, 'idempotency_key_reused');
    }
    const visit = admin.visits.find((one) => one.visit_id === id);
    if (!visit) return problem(404, 'visit_not_found');
    if (visit.status !== 'inside') return problem(409, 'visit_not_open');
    Object.assign(visit, {
      status: 'forced_out',
      check_out_at: '2026-12-28T12:00:00Z',
      closed_by_admin: true,
      closing_admin: 'Asha Rao',
      force_out_reason: body.reason_code,
      force_out_note: body.note,
    });
    const reply = { id, status: 'checked_out', check_out_method: 'force_out' };
    admin.forcedOut.set(key, { sent, reply });
    return json(reply);
  }

  /** Why the server refuses a value, or undefined. */
  function badValue({ default: sample, minimum, maximum }, value) {
    if (typeof sample !== typeof value || Array.isArray(sample) !== Array.isArray(value)) {
      return 'wrong_type';
    }
    if (typeof value === 'number') {
      if (!Number.isInteger(value)) return 'wrong_type';
      return value < minimum || value > maximum ? 'out_of_range' : undefined;
    }
    if (!Array.isArray(value)) return undefined;
    if (value.length < minimum) return 'empty';
    if (value.length > maximum) return 'too_many';
    if (!value.every((code) => /^\+[1-9]\d{0,2}$/.test(code))) return 'bad_code';
    return new Set(value).size < value.length ? 'duplicate' : undefined;
  }

  /** All or none, as the server does it. */
  function changeSettings(body) {
    const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);
    for (const [setting, { value }] of Object.entries(body)) {
      const known = admin.settings[setting];
      const reason = known ? badValue(known, value) : 'unknown';
      if (reason) return problem(422, 'setting_invalid', { setting, reason });
    }
    const changed = Object.keys(body).filter(
      (name) => !same(admin.settings[name].value, body[name].value),
    );
    for (const setting of changed) {
      const current_value = admin.settings[setting].value;
      if (!same(current_value, body[setting].expected_value)) {
        return problem(409, 'setting_changed', { setting, current_value });
      }
    }
    for (const name of changed) admin.settings[name].value = body[name].value;
    return json({ changed });
  }

  /** Indian numbers only, or null. */
  function normal(typed) {
    const digits = typed.replace(/\D/g, '').slice(-10);
    return /^[6-9]\d{9}$/.test(digits) ? `+91${digits}` : null;
  }

  /** The server's checks of a new number and a new site. Undefined is one that stays. */
  function refuse({ number, site, confirmed, id }) {
    if (number === null) return problem(422, 'mobile_invalid');
    if (site && !admin.choices.sites.some((one) => one.id === site && one.active)) {
      return problem(404, 'site_not_found');
    }
    const other = admin.hosts.find((host) => number && host.mobile === number && host.id !== id);
    if (!other || confirmed) return null;
    const details = { host_id: other.id, host_name: other.name, host_active: other.active };
    return problem(409, 'host_mobile_in_use', details);
  }

  function oneHost(id, method, body) {
    const host = admin.hosts.find((one) => one.id === id);
    if (!host) return problem(404, 'host_not_found');
    if (method === 'GET') return json(shownHost(host));
    const { confirm_duplicate, mobile, ...fields } = body;
    const number = mobile === undefined ? undefined : normal(mobile);
    const refused = refuse({ number, site: fields.site_id, confirmed: confirm_duplicate, id });
    if (refused) return refused;
    Object.assign(host, fields, number && { mobile: number });
    return json({ changed: [...Object.keys(fields), ...(number ? ['mobile'] : [])] });
  }

  // Guards and their devices

  const shownGuard = ({ id, user_code, name, active, site_id, mobile }) => ({
    ...{ id, user_code, name, active, site_id },
    mobile_last4: mobile.slice(-4),
  });
  const isLast = (guard) =>
    guard.active &&
    !admin.guards.some(
      (one) => one !== guard && one.active && one.site_id === guard.site_id,
    );
  const newCode = (code) => {
    admin.codesMade.push(code);
    return code;
  };
  const newPin = () => newCode(String(700100 + admin.codesMade.length));

  function refuseNumber(mobile, confirmed, id) {
    const number = normal(mobile);
    if (!number) return problem(422, 'mobile_invalid');
    const other = admin.guards.find((guard) => guard.mobile === number && guard.id !== id);
    if (!other || confirmed) return null;
    const details = { user_id: other.id, user_name: other.name, user_active: other.active };
    return problem(409, 'guard_mobile_in_use', details);
  }
  const isOpenSite = (id) => admin.choices.sites.some((site) => site.id === id && site.active);

  function addGuard({ confirm_duplicate, ...body }) {
    const code = body.user_code.toLowerCase();
    if (!isOpenSite(body.site_id)) return problem(404, 'site_not_found');
    if (admin.guards.some((guard) => guard.user_code === code)) {
      return problem(409, 'user_code_in_use');
    }
    const refused = refuseNumber(body.mobile, confirm_duplicate);
    if (refused) return refused;
    const id = `user-new-${admin.guards.length + 1}`;
    const mobile = normal(body.mobile);
    admin.guards.push(fakeGuard(id, { ...body, user_code: code, mobile, must_change_pin: true }));
    return json({ id, temporary_pin: newPin() }, 201);
  }

  // The same order of checks as the server: the site, the last guard, the number.
  function changeGuard(guard, { confirm_duplicate, confirm_last_guard, mobile, ...fields }) {
    const moves = fields.site_id !== undefined && fields.site_id !== guard.site_id;
    if (moves && !isOpenSite(fields.site_id)) return problem(404, 'site_not_found');
    if (moves && isLast(guard) && !confirm_last_guard) return problem(409, 'last_active_guard');
    const refused = mobile !== undefined && refuseNumber(mobile, confirm_duplicate, guard.id);
    if (refused) return refused;
    Object.assign(guard, fields, mobile !== undefined && { mobile: normal(mobile) });
    if (moves) guard.shift = null;
    return json({ changed: [...Object.keys(fields), ...(mobile !== undefined ? ['mobile'] : [])] });
  }

  const nothing = () => new Response(null, { status: 204 });
  const guardActions = {
    disable: (guard, body) => {
      if (isLast(guard) && !body?.confirm_last_guard) return problem(409, 'last_active_guard');
      Object.assign(guard, { active: false, shift: null });
      return nothing();
    },
    enable: (guard) => {
      guard.active = true;
      return nothing();
    },
    'reset-pin': (guard) => {
      Object.assign(guard, { must_change_pin: true, locked_until: null });
      return json({ temporary_pin: newPin() });
    },
    'backup-code': () => json({ backup_code: newCode(`K7M2-9QXD-${admin.codesMade.length}F`) }),
  };

  function oneGuard(id, action, method, body) {
    const guard = admin.guards.find((one) => one.id === id);
    if (!guard) return problem(404, 'user_not_found');
    if (action) return guardActions[action](guard, body);
    if (method === 'PATCH') return changeGuard(guard, body);
    const { must_change_pin, locked_until, shift } = guard;
    const more = { must_change_pin, locked_until, shift, last_active_at_site: isLast(guard) };
    return json({ ...shownGuard(guard), ...more });
  }

  function listDevices(_, query) {
    const { user_id: user, site_id: site, revoked, ...where } = Object.fromEntries(query);
    const lines = admin.devices
      .map((device) => {
        const { user_code, name: user_name, site_id } = admin.guards.find(
          (guard) => guard.id === device.user_id,
        );
        return { ...device, user_code, user_name, site_id };
      })
      .filter(
        (device) =>
          (!user || device.user_id === user) &&
          (!site || device.site_id === site) &&
          (!revoked || String(device.revoked_at !== null) === revoked),
      );
    const { rows: items, next_cursor } = page(lines, where);
    return json({ items, next_cursor });
  }

  /** The whole phone, for every guard. */
  function blockPhone(id) {
    const phone = admin.devices.find((device) => device.id === id)?.device_uid;
    if (!phone) return problem(404, 'device_not_found');
    for (const device of admin.devices) {
      if (device.device_uid === phone) device.revoked_at ??= '2026-12-28T04:30:00Z';
    }
    return nothing();
  }

  const routes = {
    '/admin/users/search': (body) => {
      const search = (body.search ?? '').toLowerCase();
      const found = admin.guards.filter(
        (guard) =>
          `${guard.name}\n${guard.user_code}`.toLowerCase().includes(search) &&
          (!body.site_id || guard.site_id === body.site_id) &&
          (body.active === undefined || guard.active === body.active),
      );
      const { rows, next_cursor } = page(found, body);
      return json({ guards: rows.map(shownGuard), next_cursor });
    },
    '/admin/users': addGuard,
    '/admin/devices': listDevices,
    '/admin/dashboard': () => json(admin.dashboard),
    '/admin/reports/approvals': report(() => admin.asked, 'state', ANSWERS),
    '/admin/reports/overrides': report(() => admin.overridden, 'reason', REASONS),
    '/admin/audit/search': (body) => {
      const { rows: events, next_cursor } = page(eventsOf(body), body);
      return json({ events, next_cursor });
    },
    '/admin/audit/export': (body) => {
      admin.looks.push('export');
      return new Response(`"Number"\r\n${eventsOf(body).length}`, {
        headers: { 'Content-Type': 'text/csv; charset=utf-8' },
      });
    },
    '/admin/audit/verify': ({ position }) => {
      const { length: until, step, broken } = admin.chain;
      const from = position ? Number(position.replace('position-', '')) : 0;
      const end = Math.min(from + step, until);
      const found = broken && broken.seq <= end ? broken : null;
      const checked_to = found ? found.seq - 1 : end;
      const done = found !== null || end === until;
      return json({
        checked_to,
        until,
        done,
        broken_seq: found?.seq ?? null,
        problem: found?.problem ?? null,
        position: done ? null : `position-${end}`,
      });
    },
    '/admin/filters': () => {
      const users = admin.guards.map(({ id, name, active }) => ({ id, name, role: 'guard', active }));
      const boss = { id: 'user-boss', name: 'Asha Rao', role: 'admin', active: true };
      return json({ ...admin.choices, users: [boss, ...users] });
    },
    '/admin/hosts/search': (body) => {
      const found = admin.hosts.filter(
        (host) =>
          host.name.toLowerCase().includes((body.search ?? '').toLowerCase()) &&
          (!body.site_id || !host.site_id || host.site_id === body.site_id) &&
          (body.active === undefined || host.active === body.active),
      );
      const { rows, next_cursor } = page(found, body);
      // JSON leaves out what is undefined: only one opened host shows the email.
      const hosts = rows.map((host) => ({ ...shownHost(host), email: undefined }));
      return json({ hosts, next_cursor });
    },
    '/admin/hosts': (body) => {
      const { confirm_duplicate, mobile, ...fields } = body;
      const number = normal(mobile);
      const refused = refuse({ number, site: fields.site_id, confirmed: confirm_duplicate });
      if (refused) return refused;
      const id = `host-new-${admin.hosts.length + 1}`;
      admin.hosts.push(fakeHost(id, { ...fields, mobile: number }));
      return json({ id }, 201);
    },
    '/admin/visits/search': (body) => {
      const found = find(body);
      if (!found) return problem(422, 'mobile_invalid');
      // The cursor is the place in the list, which is enough here.
      const start = Number(body.cursor ?? 0);
      const end = start + body.limit;
      return json({
        visits: found
          .slice(start, end)
          .map((visit) => Object.fromEntries(LINE.map((name) => [name, visit[name]]))),
        next_cursor: end < found.length ? String(end) : null,
      });
    },
    '/admin/visits/export': (body) => {
      admin.looks.push('export');
      return new Response(`"Visitor name"\r\n${find(body).length}`, {
        headers: { 'Content-Type': 'text/csv; charset=utf-8' },
      });
    },
  };

  return (path, body, query, method, headers) => {
    const [, closing] = path.match(/^\/admin\/visits\/([^/]+)\/force-out$/) ?? [];
    if (closing) return forceOut(closing, body, headers);
    if (path === '/admin/settings') {
      if (method === 'PATCH') return changeSettings(body);
      const { utc_offset_minutes: display_utc_offset_minutes } = admin.choices;
      return json({ settings: admin.settings, display_utc_offset_minutes });
    }
    if (routes[path]) return routes[path](body, query);
    const [, hostId] = path.match(/^\/admin\/hosts\/([^/]+)$/) ?? [];
    if (hostId) return oneHost(hostId, method, body);
    const [, userId, action] =
      path.match(/^\/admin\/users\/([^/]+)(?:\/([a-z-]+))?$/) ?? [];
    if (userId) return oneGuard(userId, action, method, body);
    const [, deviceId] = path.match(/^\/admin\/devices\/([^/]+)\/revoke$/) ?? [];
    if (deviceId) return blockPhone(deviceId);
    const [, id, which] = path.match(/^\/admin\/visits\/([^/]+)(?:\/photo\/(entry|exit))?$/) ?? [];
    if (!id) return null;
    const visit = admin.visits.find((one) => one.visit_id === id);
    if (!visit) return problem(404, 'visit_not_found');
    if (which === 'exit' && !visit.has_exit_photo) return problem(404, 'photo_not_found');
    admin.looks.push(`${which ?? 'visit'} ${id}`);
    if (!which) return json(visit);
    return new Response(new Uint8Array([255, 216, 255]), {
      headers: { 'Content-Type': 'image/jpeg' },
    });
  };
}

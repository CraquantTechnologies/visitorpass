// What the admin's register holds in the fake API.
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
  users: [{ id: 'user-g1', name: 'Ravi', role: 'guard', active: true }],
  utc_offset_minutes: 330,
});

export const HOSTS = [
  { id: 'host-1', name: 'Asha Rao', department: 'Stores', active: true },
  { id: 'host-2', name: 'Ashok Jain', department: null, active: false },
];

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
  mobile: '+919876501234',
  purpose: 'Quarterly service',
  id_type: null,
  id_last4: null,
  consent_version: 'v1',
  consent_at: '2026-12-28T04:29:00Z',
  entry_guard: 'Ravi',
  exit_guard: null,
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
];

/** The admin's register behind the fake API. admin.visits holds adminVisit()s, the newest first. */
export function fakeRegister(admin, { json, problem }) {
  Object.assign(admin, {
    choices: choices(),
    hosts: HOSTS,
    visits: [],
    looks: [], // every audited look: 'visit <id>', 'entry <id>', 'exit <id>' or 'export'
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

  const routes = {
    '/admin/filters': () => json(admin.choices),
    '/admin/hosts/search': (body) => {
      const found = admin.hosts.filter((host) =>
        host.name.toLowerCase().includes(body.search.toLowerCase()),
      );
      const hosts = found.slice(0, body.limit);
      return json({ hosts, next_cursor: found.length > hosts.length ? hosts.at(-1).id : null });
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

  return (path, body) => {
    if (routes[path]) return routes[path](body);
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

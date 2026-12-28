// The filters of the register, the reports and the audit trail. All but the search text are kept in
// the address, so that reload and Back work. The search text can be a name or a mobile, so it is
// never put there.
import { addDays, daysIn, isDay } from './clock.js';

export const STATUSES = ['inside', 'left', 'forced_out'];
export const TYPES = ['visitor', 'vendor', 'contractor', 'delivery', 'interview', 'other'];
export const APPROVALS = ['none', 'pending', 'approved', 'approved_from', 'rejected', 'expired'];

// The answers a report counts: every request has one of these.
export const ANSWERS = APPROVALS.filter((state) => state !== 'none');
export const HOST_STATES = ['active', 'off'];
export const PHONE_STATES = ['open', 'blocked'];
export const REASONS = ['sms_not_received', 'phone_off_or_no_signal', 'other'];

// The same limits as the backend's (app/routes/admin_visits.py and days.py).
export const REGISTER_DAYS = 366;
export const EXPORT_DAYS = 92; // also of the reports and the audit trail
const FIRST_VIEW_DAYS = 7;

function firstView(clock) {
  const to = clock.today();
  return { from: addDays(to, 1 - FIRST_VIEW_DAYS), to };
}

const pick = (params) => (name, values) =>
  values.includes(params.get(name)) ? params.get(name) : '';

const idsOf = (items) => items.map(({ id }) => id);

function readDays(params, clock) {
  const days = { from: params.get('from'), to: params.get('to') };
  return isDay(days.from) && isDay(days.to) ? days : firstView(clock);
}

/**
 * The days, the site and some choices from the address: values is { name: what it can be }.
 * Values it cannot mean are left out.
 */
export function readChoices(params, { choices, clock }, values) {
  const oneOf = pick(params);
  return {
    ...readDays(params, clock),
    site: oneOf('site', idsOf(choices.sites)),
    ...Object.fromEntries(Object.entries(values).map(([name, list]) => [name, oneOf(name, list)])),
  };
}

/** The register's filters from the address. */
export function readFilters(params, choices, clock) {
  const oneOf = pick(params);
  const site = oneOf('site', idsOf(choices.sites));
  const gates = choices.gates.filter((gate) => !site || gate.site_id === site);
  return {
    ...readDays(params, clock),
    allDays: params.get('days') === 'all',
    site,
    gate: oneOf('gate', idsOf(gates)),
    status: oneOf('status', STATUSES),
    type: oneOf('type', TYPES),
    host: params.get('host') ?? '',
    approval: oneOf('approval', APPROVALS),
  };
}

export function toAddress(filters, clock) {
  const { from, to, allDays, ...others } = filters;
  const params = new URLSearchParams();
  const usual = firstView(clock);
  if (allDays) params.set('days', 'all');
  else if (from !== usual.from || to !== usual.to) {
    params.set('from', from);
    params.set('to', to);
  }
  for (const [name, value] of Object.entries(others)) if (value) params.set(name, value);
  return params.toString();
}

/** The filters of the host list, which has no days. */
export function readHostFilters(params, choices) {
  const oneOf = pick(params);
  return { site: oneOf('site', idsOf(choices.sites)), state: oneOf('state', HOST_STATES) };
}

/** Of the guards and of their devices. Both tabs keep the filters of the other one. */
export function readGuardFilters(params, choices) {
  const oneOf = pick(params);
  const guards = choices.users.filter(({ role }) => role === 'guard');
  return {
    ...readHostFilters(params, choices),
    guard: oneOf('guard', idsOf(guards)),
    phones: oneOf('phones', PHONE_STATES),
  };
}

/** For the filters without days. */
export const toHostAddress = (filters) =>
  new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();

/** The request's body, for the list and for the export. */
export function toBody(filters, search) {
  return {
    date_from: filters.allDays ? undefined : filters.from,
    date_to: filters.allDays ? undefined : filters.to,
    site_id: filters.site || undefined,
    gate_id: filters.gate || undefined,
    status: filters.status || undefined,
    visitor_type: filters.type || undefined,
    host_id: filters.host || undefined,
    approval: filters.approval || undefined,
    search: search || undefined,
  };
}

/** The error code for days that the list cannot show, or null. */
export function listProblem({ from, to, allDays }) {
  if (allDays) return null;
  if (daysIn(from, to) < 1) return 'days_reversed';
  return daysIn(from, to) > REGISTER_DAYS ? 'days_too_many' : null;
}

/** The same for the reports and the audit trail. */
export function reportProblem({ from, to }) {
  if (daysIn(from, to) < 1) return 'days_reversed';
  return daysIn(from, to) > EXPORT_DAYS ? 'report_days_too_many' : null;
}

export function exportProblem(filters) {
  if (filters.allDays) return 'export_needs_days';
  if (daysIn(filters.from, filters.to) > EXPORT_DAYS) return 'export_days_too_many';
  return listProblem(filters);
}

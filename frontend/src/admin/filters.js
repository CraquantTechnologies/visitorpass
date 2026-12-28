// The register's filters. All but the search text are kept in the address, so that reload and Back
// work. The search text can be a name or a mobile, so it is never put there.
import { addDays, daysIn, isDay } from './clock.js';

export const STATUSES = ['inside', 'left', 'forced_out'];
export const TYPES = ['visitor', 'vendor', 'contractor', 'delivery', 'interview', 'other'];
export const APPROVALS = ['none', 'pending', 'approved', 'approved_from', 'rejected', 'expired'];

// The same limits as the backend's (app/routes/admin_visits.py).
export const REGISTER_DAYS = 366;
export const EXPORT_DAYS = 92;
const FIRST_VIEW_DAYS = 7;

function firstView(clock) {
  const to = clock.today();
  return { from: addDays(to, 1 - FIRST_VIEW_DAYS), to };
}

/** What the address asks for. Values it cannot mean are left out. */
export function readFilters(params, choices, clock) {
  const oneOf = (name, values) => (values.includes(params.get(name)) ? params.get(name) : '');
  const site = oneOf(
    'site',
    choices.sites.map(({ id }) => id),
  );
  const gates = choices.gates.filter((gate) => !site || gate.site_id === site);
  const days = { from: params.get('from'), to: params.get('to') };
  return {
    ...(isDay(days.from) && isDay(days.to) ? days : firstView(clock)),
    allDays: params.get('days') === 'all',
    site,
    gate: oneOf(
      'gate',
      gates.map(({ id }) => id),
    ),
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

export function exportProblem(filters) {
  if (filters.allDays) return 'export_needs_days';
  if (daysIn(filters.from, filters.to) > EXPORT_DAYS) return 'export_days_too_many';
  return listProblem(filters);
}

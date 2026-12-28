// What the host screens share. A mobile is only ever in a field and in a request's body.

/** The choice "All sites" in a form. In a request it is null. */
export const ALL_SITES = 'all';

export const toSiteId = (site) => (site === ALL_SITES ? null : site);

/** The other admin screens say something else for this code: there it is about the search. */
export const hostError = (code) => (code === 'mobile_invalid' ? 'host_mobile_invalid' : code);

/** The end of the mobile, all that a screen may show. */
export const lastDigits = (t, { mobile_last4: digits }) =>
  digits ? t('admin.hosts.last4', { digits }) : t('admin.hosts.noMobile');

export const stateOf = (t, { active }) => t(active ? 'admin.hosts.active' : 'admin.hosts.off');

export const fieldsOf = (host) => ({
  name: host.name,
  email: host.email ?? '',
  department: host.department ?? '',
  site: host.site_id ?? ALL_SITES,
});

/** A form's fields as the API takes them. */
export const toFields = ({ name, email, department, site }) => ({
  name: name.trim(),
  email: email.trim() || null,
  department: department.trim() || null,
  site_id: toSiteId(site),
});

/** Only the fields that differ from the saved host. */
export function changesOf(host, values) {
  const changed = Object.entries(toFields(values)).filter(([name, value]) => value !== host[name]);
  return Object.fromEntries(changed);
}

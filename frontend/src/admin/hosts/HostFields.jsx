import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import Field from '../Field.jsx';
import { ALL_SITES } from './hosts.js';

/**
 * Everything about a host but the mobile, which goes between the name and the rest as children.
 * ownSite is the saved host's site: it is offered even if it is no longer active.
 */
export default function HostFields({ values, onChange, ownSite, children }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const change = (name) => (value) => onChange({ ...values, [name]: value });
  const sites = choices.sites.filter((site) => site.active || site.id === ownSite);
  return (
    <>
      <Field
        label={t('admin.hosts.name')}
        required
        maxLength={100}
        autoComplete="off"
        value={values.name}
        onChange={change('name')}
      />
      {children}
      <Field
        label={t('admin.hosts.email')}
        type="email"
        maxLength={254}
        autoComplete="off"
        value={values.email}
        onChange={change('email')}
      />
      <Field
        label={t('admin.hosts.department')}
        maxLength={100}
        autoComplete="off"
        value={values.department}
        onChange={change('department')}
      />
      <label className="field">
        {t('admin.hosts.site')}
        <select
          required
          value={values.site}
          onChange={(event) => change('site')(event.target.value)}
        >
          {values.site === '' && <option value="">{t('admin.hosts.chooseSite')}</option>}
          <option value={ALL_SITES}>{t('admin.filters.allSites')}</option>
          {sites.map((site) => (
            <option key={site.id} value={site.id}>
              {site.active ? site.name : t('admin.filters.inactive', { name: site.name })}
            </option>
          ))}
        </select>
      </label>
    </>
  );
}

/** A full number, typed anew. Never filled in, neither here nor by the browser. */
export function MobileField({ label, value, onChange }) {
  const { t } = useLanguage();
  return (
    <Field
      label={t(label)}
      required
      inputMode="tel"
      maxLength={32}
      autoComplete="off"
      value={value}
      onChange={onChange}
    />
  );
}

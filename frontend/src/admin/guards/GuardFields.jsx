import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import Field from '../Field.jsx';

/**
 * The name and the site, with children between them. ownSite is the saved guard's site: it is
 * offered even if it is no longer active. A guard always has exactly one site.
 */
export default function GuardFields({ values, onChange, ownSite, children }) {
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
      <label className="field">
        {t('admin.guards.site')}
        <select
          required
          value={values.site}
          onChange={(event) => change('site')(event.target.value)}
        >
          {values.site === '' && <option value="">{t('admin.hosts.chooseSite')}</option>}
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

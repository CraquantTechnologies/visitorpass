import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import DayFilters from '../DayFilters.jsx';
import { ACTIONS, ACTORS, ENTITIES } from '../events.js';

/** Days, event, what it is about, who acted, and a search. */
export default function AuditFilters(props) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const texts = (prefix, codes) => codes.map((code) => [code, t(`${prefix}.${code}`)]);
  const person = ({ name, role, active }) => {
    const shown = `${name} (${t(`admin.actor.${role}`)})`;
    return active ? shown : t('admin.filters.inactive', { name: shown });
  };
  return (
    <DayFilters
      {...props}
      searchHint={t('admin.audit.searchHint')}
      submit={t('admin.audit.apply')}
      choices={[
        {
          name: 'action',
          label: t('admin.audit.what'),
          options: texts('admin.event', ACTIONS),
        },
        {
          name: 'about',
          label: t('admin.audit.about'),
          options: texts('admin.entity', ENTITIES),
        },
        { name: 'by', label: t('admin.audit.by'), options: texts('admin.actor', ACTORS) },
        {
          name: 'person',
          label: t('admin.audit.person'),
          options: choices.users.map((user) => [user.id, person(user)]),
        },
      ]}
    />
  );
}

import { Link, useLocation } from 'react-router-dom';

import { useLanguage } from '../../i18n/context.js';
import Question from './Question.jsx';

// What the server calls the one who has the number: host_id, host_name and host_active, or user_...
const PREFIX = { hosts: 'host', guards: 'user' };

/** For a host or a guard. other is what the server says about the one who has the number. */
export default function DuplicateMobile({ kind = 'hosts', other, busy, onSave, onCancel }) {
  const { t } = useLanguage();
  const { search } = useLocation();
  const about = (name) => other[`${PREFIX[kind]}_${name}`];
  return (
    <Question
      text={t(about('active') ? 'admin.hosts.inUse' : 'admin.hosts.inUseOff', {
        name: about('name'),
      })}
      yes={t('admin.hosts.saveAnyway')}
      busy={busy}
      onYes={onSave}
      onCancel={onCancel}
    >
      <Link to={{ pathname: `/admin/${kind}/${about('id')}`, search }}>
        {t(`admin.${kind}.openOther`)}
      </Link>
    </Question>
  );
}

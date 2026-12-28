import { Link, useLocation } from 'react-router-dom';

import { useLanguage } from '../../i18n/context.js';
import Question from './Question.jsx';

/** other is what the server says about the host who has the number: host_id, name and active. */
export default function DuplicateMobile({ other, busy, onSave, onCancel }) {
  const { t } = useLanguage();
  const { search } = useLocation();
  return (
    <Question
      text={t(other.host_active ? 'admin.hosts.inUse' : 'admin.hosts.inUseOff', {
        name: other.host_name,
      })}
      yes={t('admin.hosts.saveAnyway')}
      busy={busy}
      onYes={onSave}
      onCancel={onCancel}
    >
      <Link to={{ pathname: `/admin/hosts/${other.host_id}`, search }}>
        {t('admin.hosts.openOther')}
      </Link>
    </Question>
  );
}

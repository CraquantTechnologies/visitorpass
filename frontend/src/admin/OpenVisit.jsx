import { Link, useLocation } from 'react-router-dom';

import { useLanguage } from '../i18n/context.js';
import { useAdmin } from './context.js';

/** To a visit, which leads back to this screen. at tells the links of a list apart. */
export default function OpenVisit({ id, at }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const { pathname, search } = useLocation();
  return (
    <Link to={`/admin/visits/${id}`} state={{ from: { pathname, search } }}>
      {t('admin.openVisit')}
      <span className="visually-hidden">, {clock.formatTime(at)}</span>
    </Link>
  );
}

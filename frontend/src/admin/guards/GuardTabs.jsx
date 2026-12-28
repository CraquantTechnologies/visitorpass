import { NavLink, useLocation } from 'react-router-dom';

import { useLanguage } from '../../i18n/context.js';

/** The guards and their devices. The address keeps the filters of both. */
export default function GuardTabs() {
  const { t } = useLanguage();
  const { search } = useLocation();
  return (
    <nav className="tabs" aria-label={t('admin.nav.guards')}>
      <NavLink end to={{ pathname: '/admin/guards', search }}>
        {t('admin.guards.title')}
      </NavLink>
      <NavLink to={{ pathname: '/admin/guards/devices', search }}>
        {t('admin.guards.devices')}
      </NavLink>
    </nav>
  );
}

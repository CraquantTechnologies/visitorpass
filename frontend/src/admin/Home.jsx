import { useEffect, useRef, useState } from 'react';

import { adminSession } from '../api/adminSession.js';
import Screen from '../guard/Screen.jsx';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';

const FEW_CODES = 3;

/** The frame of the admin area. The dashboard comes in slice 5b. */
export default function Home({ onSignedOut }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction();
  const [admin, setAdmin] = useState(null);

  // A lost session is handled in AdminArea; the message here is for a network or server fault.
  const load = () => run(async () => setAdmin(await adminSession.sendSignedIn('/admin/me')));
  const first = useRef(load);
  useEffect(() => {
    const timer = setTimeout(() => first.current(), 0);
    return () => clearTimeout(timer);
  }, []);

  const signOut = () =>
    run(async () => onSignedOut((await adminSession.signOut()) ? null : 'signout_unconfirmed'));

  return (
    <Screen title={t('admin.home.title')} error={error}>
      {admin && (
        <>
          <p>{t('admin.home.signedIn', { name: admin.name, client: admin.tenant_name })}</p>
          {admin.recovery_codes_left <= FEW_CODES && (
            <p className="notice">
              {t('admin.home.fewCodes', { count: admin.recovery_codes_left })}
            </p>
          )}
          <p>{t('admin.home.placeholder')}</p>
        </>
      )}
      {!admin && !error && <p>{t('common.wait')}</p>}
      {!admin && error && (
        <button type="button" className="primary" onClick={load}>
          {t('common.retry')}
        </button>
      )}
      <button type="button" disabled={busy} onClick={signOut}>
        {t('common.signOut')}
      </button>
    </Screen>
  );
}

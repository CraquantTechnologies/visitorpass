import { useEffect, useState } from 'react';

import { errorCode } from '../api/client.js';
import { sendSignedIn } from '../api/session.js';
import { useLanguage } from '../i18n/context.js';
import Screen from './Screen.jsx';

/**
 * Asks the server where the guard is up to. On app start there is no access token yet, so this
 * call refreshes the session first. If the server refuses, GuardArea goes back to sign-in.
 */
export default function LoadStatus({ onStatus, onPinChangeRequired }) {
  const { t } = useLanguage();
  const [error, setError] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false;
    sendSignedIn('/me').then(
      (status) => {
        if (!stale) onStatus(status);
      },
      (caught) => {
        if (stale) return;
        const code = errorCode(caught);
        if (code === 'pin_change_required') onPinChangeRequired();
        else setError(code);
      },
    );
    return () => {
      stale = true;
    };
  }, [attempt, onStatus, onPinChangeRequired]);

  function retry() {
    setError(null);
    setAttempt(attempt + 1);
  }

  return (
    <Screen title={t('loading.title')} error={error}>
      {error ? (
        <button type="button" className="primary" onClick={retry}>
          {t('common.retry')}
        </button>
      ) : (
        <p>{t('common.wait')}</p>
      )}
    </Screen>
  );
}

import { useEffect, useState } from 'react';

import { errorCode } from '../api/client.js';
import { sendSignedIn } from '../api/session.js';
import { useLanguage } from '../i18n/context.js';
import Icon from '../ui/Icon.jsx';
import Screen from './Screen.jsx';
import SignOutButton from './SignOutButton.jsx';
import { useAction } from './useAction.js';

export default function PickGate({ notice = null, onStarted, onSignedOut }) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction(notice);
  const [gates, setGates] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let stale = false;
    sendSignedIn('/gates').then(
      (list) => {
        if (!stale) setGates(list);
      },
      (caught) => {
        if (!stale) setError(errorCode(caught));
      },
    );
    return () => {
      stale = true;
    };
  }, [attempt, setError]);

  function reload() {
    setGates(null);
    setAttempt(attempt + 1);
  }

  function pick(gate) {
    run(
      async () => {
        await sendSignedIn('/shifts/start', { method: 'POST', body: { gate_id: gate.id } });
        onStarted();
      },
      (failure) => {
        if (failure === 'gate_not_found') reload();
        if (failure !== 'shift_already_open') return false;
        onStarted(); // for example from another tab: show the shift that is open
        return true;
      },
    );
  }

  return (
    <Screen title={t('gates.title')} error={error}>
      {gates === null && (!error || error === notice) && <p>{t('common.wait')}</p>}
      {gates === null && error && error !== notice && (
        <button
          type="button"
          className="primary"
          onClick={() => {
            setError(null);
            reload();
          }}
        >
          {t('common.retry')}
        </button>
      )}
      {gates?.length === 0 && <p>{t('gates.none')}</p>}
      {gates?.length > 0 && (
        <ul className="gates">
          {gates.map((gate) => (
            <li key={gate.id}>
              <button type="button" disabled={busy} onClick={() => pick(gate)}>
                <Icon name="pin" />
                {gate.name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <SignOutButton label={t('common.signOut')} disabled={busy} onSignedOut={onSignedOut} />
    </Screen>
  );
}

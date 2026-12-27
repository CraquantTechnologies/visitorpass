import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import Field, { CodeField } from './Field.jsx';
import { useStep } from './useStep.js';

/** Step 2: the authenticator's code, or a recovery code. */
export default function EnterCode({ pendingToken, onSignedIn, onRestart }) {
  const { t } = useLanguage();
  const { busy, error, setError, post } = useStep(pendingToken, onRestart);
  const [recovery, setRecovery] = useState(false);
  const [code, setCode] = useState('');

  const complete = recovery ? code.trim() !== '' : code.length === 6;

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    setCode('');
    post('verify', recovery ? { recovery_code: code.trim() } : { code }, onSignedIn);
  }

  function change() {
    setRecovery(!recovery);
    setCode('');
    setError(null);
  }

  return (
    <Screen title={t('admin.code.title')} error={error}>
      <p>{t(recovery ? 'admin.code.recoveryHelp' : 'admin.code.help')}</p>
      <form onSubmit={submit} autoComplete="off">
        {recovery ? (
          <Field
            label={t('admin.code.recoveryLabel')}
            maxLength={32}
            autoComplete="off"
            value={code}
            onChange={setCode}
          />
        ) : (
          <CodeField label={t('admin.code.label')} value={code} onChange={setCode} />
        )}
        <button type="submit" className="primary" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('admin.code.submit')}
        </button>
      </form>
      <button type="button" className="link" disabled={busy} onClick={change}>
        {t(recovery ? 'admin.code.useApp' : 'admin.code.useRecovery')}
      </button>
      <button type="button" disabled={busy} onClick={() => onRestart()}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

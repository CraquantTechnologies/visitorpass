import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import { useStep } from './useStep.js';

/**
 * Shows the recovery codes, once. The authenticator is turned on only by "I saved them": an admin
 * who closes the page here sets up again and gets new codes.
 */
export default function RecoveryCodes({ pendingToken, codes, onSignedIn, onRestart }) {
  const { t } = useLanguage();
  const { busy, error, post } = useStep(pendingToken, onRestart);
  const [copied, setCopied] = useState(null); // the text to show after pressing Copy

  async function copy() {
    try {
      await navigator.clipboard.writeText(codes.join('\n'));
      setCopied('admin.recovery.copied');
    } catch {
      setCopied('admin.recovery.copyFailed');
    }
  }

  return (
    <Screen title={t('admin.recovery.title')} error={error}>
      <p>{t('admin.recovery.help')}</p>
      <ol className="card">
        {codes.map((code) => (
          <li key={code} className="secret">
            {code}
          </li>
        ))}
      </ol>
      <button type="button" onClick={copy}>
        {t('admin.recovery.copy')}
      </button>
      <p role="status">{copied && t(copied)}</p>
      <button
        type="button"
        className="primary"
        disabled={busy}
        onClick={() => post('totp/finish', {}, onSignedIn)}
      >
        {busy ? t('common.wait') : t('admin.recovery.saved')}
      </button>
    </Screen>
  );
}

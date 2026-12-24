import { useState } from 'react';

import { send } from '../api/client.js';
import { saveTokens } from '../api/session.js';
import { useLanguage } from '../i18n/context.js';
import { saveTenantCode } from './device.js';
import Screen from './Screen.jsx';
import { useAction } from './useAction.js';

const OTP_LENGTH = 6;
const NOT_SENT = { rate_limited: 'otp_rate_limited', failed: 'sms_unavailable' };
// After these the PIN step has to be done again.
const BACK_TO_SIGN_IN = new Set([
  'pending_token_expired',
  'invalid_credentials',
  'account_locked',
  'device_revoked',
]);

/** Step 2: the OTP, or a backup code. There is no resend: Back and the PIN send a new OTP. */
export default function OneTimeCode({ login, onSignedIn, onBack }) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction(NOT_SENT[login.otp] ?? null);
  const [backup, setBackup] = useState(login.otp !== 'sent');
  const [code, setCode] = useState('');

  const complete = backup ? code.trim() !== '' : code.length === OTP_LENGTH;

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    setCode('');
    run(
      async () => {
        const tokens = await send('/auth/otp/verify', {
          method: 'POST',
          body: {
            pending_token: login.pendingToken,
            [backup ? 'backup_code' : 'otp']: code.trim(),
          },
        });
        saveTokens(tokens);
        saveTenantCode(login.entered.tenantCode);
        onSignedIn();
      },
      (failure) => {
        if (!BACK_TO_SIGN_IN.has(failure)) return false;
        onBack(failure);
        return true;
      },
    );
  }

  function switchKind() {
    setBackup(!backup);
    setCode('');
    setError(null);
  }

  const kind = backup
    ? { inputMode: 'text', autoCapitalize: 'characters', maxLength: 32 }
    : { inputMode: 'numeric', maxLength: OTP_LENGTH };

  return (
    <Screen title={t(backup ? 'code.backupTitle' : 'code.otpTitle')} error={error} focusTitle={false}>
      <p>{t(backup ? 'code.backupHelp' : 'code.otpHelp')}</p>
      <form onSubmit={submit} autoComplete="off">
        <label className="field">
          {t(backup ? 'code.backupLabel' : 'code.otpLabel')}
          <input
            key={backup ? 'backup' : 'otp'}
            {...kind}
            type="text"
            className="code"
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            autoFocus
            value={code}
            onChange={(event) =>
              setCode(backup ? event.target.value : event.target.value.replace(/\D/g, ''))
            }
          />
        </label>
        <button type="submit" className="primary" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('code.submit')}
        </button>
      </form>
      <button type="button" className="link" disabled={busy} onClick={switchKind}>
        {t(backup ? 'code.useOtp' : 'code.useBackup')}
      </button>
      <button type="button" disabled={busy} onClick={() => onBack(null)}>
        {t('common.back')}
      </button>
      <p className="hint">{t('code.newCodeHint')}</p>
    </Screen>
  );
}

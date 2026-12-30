import { useState } from 'react';

import { send } from '../api/client.js';
import { useLanguage } from '../i18n/context.js';
import { deviceId, savedTenantCode } from './device.js';
import { Wordmark } from './GuardBar.jsx';
import PinPad, { PIN_LENGTH } from './PinPad.jsx';
import Screen from './Screen.jsx';
import { useAction } from './useAction.js';

// The server sends the SMS before it replies, so allow longer than for other calls.
const LOGIN_TIMEOUT_MS = 20_000;

const codeField = {
  type: 'text',
  autoComplete: 'off',
  autoCapitalize: 'none',
  autoCorrect: 'off',
  spellCheck: false,
  maxLength: 20,
};

/** Step 1. notice is the reason the guard was brought back here, if any. */
export default function SignIn({ notice, entered, onPinAccepted }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction(notice);
  const [tenantCode, setTenantCode] = useState(entered?.tenantCode ?? savedTenantCode());
  const [userCode, setUserCode] = useState(entered?.userCode ?? '');
  const [pin, setPin] = useState('');

  const complete = tenantCode.trim() && userCode.trim() && pin.length === PIN_LENGTH;

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    const codes = { tenantCode: tenantCode.trim().toLowerCase(), userCode: userCode.trim() };
    setPin('');
    run(async () => {
      const reply = await send('/auth/login', {
        method: 'POST',
        body: {
          tenant_code: codes.tenantCode,
          user_code: codes.userCode,
          pin,
          device_id: deviceId(),
        },
        timeoutMs: LOGIN_TIMEOUT_MS,
      });
      onPinAccepted({ pendingToken: reply.pending_token, otp: reply.otp, entered: codes });
    });
  }

  return (
    <>
      <p className="brand">
        <Wordmark />
      </p>
      <Screen title={t('signIn.title')} error={error}>
        <form onSubmit={submit} autoComplete="off">
          <label className="field">
            {t('signIn.tenantCode')}
            <input
              {...codeField}
              value={tenantCode}
              onChange={(event) => setTenantCode(event.target.value)}
            />
          </label>
          <label className="field">
            {t('signIn.userCode')}
            <input
              {...codeField}
              value={userCode}
              onChange={(event) => setUserCode(event.target.value)}
            />
          </label>
          <PinPad label={t('signIn.pin')} value={pin} onChange={setPin} disabled={busy} />
          <button type="submit" className="primary" disabled={!complete || busy}>
            {busy ? t('common.wait') : t('signIn.submit')}
          </button>
        </form>
        <p className="hint">{t('signIn.needsNetwork')}</p>
      </Screen>
    </>
  );
}

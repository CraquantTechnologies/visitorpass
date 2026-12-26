import { useState } from 'react';

import { errorCode } from '../../api/client.js';
import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import { NO_SENDS } from './draft.js';
import { sendCode } from './sendCode.js';

const NEEDS_OTP = new Set(['otp_required', 'otp_token_invalid']);

export default function Mobile({ entry, go, cancel, lookUp }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction(entry.notice);
  const [typed, setTyped] = useState(entry.mobile);
  const mobile = typed.trim();

  /** What belongs to the number typed before must not follow a new one. */
  function changes() {
    if (mobile === entry.mobile) return { returnTo: null };
    return {
      returnTo: null,
      mobile,
      otpToken: null,
      otpSends: NO_SENDS,
      visitorId: null,
      form: entry.visitorId ? { ...entry.form, name: '', company: '' } : entry.form,
    };
  }

  function submit(event) {
    event.preventDefault();
    if (mobile === '' || busy) return;
    const patch = changes();
    const now = { ...entry, ...patch };
    run(async () => {
      try {
        await lookUp(mobile, now.otpToken, patch);
      } catch (caught) {
        if (!NEEDS_OTP.has(errorCode(caught))) throw caught;
        const sent = await sendCode(mobile, now.otpSends);
        go('otp', { ...patch, otpToken: null, otpSends: sent.otpSends, notice: sent.error });
      }
    });
  }

  return (
    <Screen title={t('mobile.title')} error={error} focusTitle={false}>
      <form onSubmit={submit} autoComplete="off">
        <label className="field">
          {t('mobile.label')}
          <input
            type="tel"
            className="code"
            autoComplete="off"
            maxLength={32}
            autoFocus
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </label>
        <p className="hint">{t('mobile.help')}</p>
        <button type="submit" className="primary" disabled={mobile === '' || busy}>
          {busy ? t('common.wait') : t('entry.continue')}
        </button>
      </form>
      <button type="button" disabled={busy} onClick={cancel}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

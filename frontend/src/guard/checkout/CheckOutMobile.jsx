import { useState } from 'react';

import { ApiError, errorCode } from '../../api/client.js';
import { useLanguage } from '../../i18n/context.js';
import { NO_SENDS, release } from '../entry/draft.js';
import { sendCode } from '../entry/sendCode.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';

const NEEDS_OTP = new Set(['otp_required', 'otp_token_invalid']);
const NEW_NUMBER = {
  otpToken: null,
  otpOverridden: false,
  otpSends: NO_SENDS,
  visit: null,
  photo: null,
  photoToken: null,
};

export default function CheckOutMobile({ draft, update, go, onBack, lookUp, post, isNoMatch }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction(draft.notice);
  const [typed, setTyped] = useState(draft.mobile);
  const mobile = typed.trim();

  function submit(event) {
    event.preventDefault();
    if (mobile === '' || busy) return;
    // What belongs to the number typed before must not follow a new one.
    const patch = mobile === draft.mobile ? {} : { ...NEW_NUMBER, mobile };
    const now = { ...draft, ...patch };
    run(
      async () => {
        try {
          await lookUp(mobile, now.otpToken, patch);
        } catch (caught) {
          if (!NEEDS_OTP.has(errorCode(caught))) throw caught;
          const sent = await sendCode(mobile, now.otpSends, post);
          if (isNoMatch(sent.error)) throw new ApiError(0, sent.error);
          const none = { otpToken: null, otpOverridden: false };
          go('otp', { ...patch, ...none, otpSends: sent.otpSends, notice: sent.error });
        }
      },
      (failure) => {
        // Someone else closed the visit: the entry that was waiting for it can go on.
        const { resume } = draft;
        if (failure === 'no_open_visit' && resume?.mobile === mobile) {
          update({ resume: release(resume) });
        }
        return false;
      },
    );
  }

  return (
    <Screen title={t('out.title')} error={error} focusTitle={false}>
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
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

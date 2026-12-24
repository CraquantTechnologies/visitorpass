import { useState } from 'react';

import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';

const REASONS = ['sms_not_received', 'phone_off_or_no_signal', 'other'];

/** Letting a visitor in without the OTP: always with a reason and a note. */
export default function Override({ busy, error, onSubmit, onBack }) {
  const { t } = useLanguage();
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const complete = reason !== '' && note.trim() !== '';

  function submit(event) {
    event.preventDefault();
    if (complete && !busy) onSubmit({ reason_code: reason, note: note.trim() });
  }

  return (
    <Screen title={t('otp.override')} error={error}>
      <p>{t('otp.overrideHelp')}</p>
      <form onSubmit={submit} autoComplete="off">
        <label className="field">
          {t('otp.reason')}
          <select value={reason} onChange={(event) => setReason(event.target.value)}>
            <option value="">{t('otp.chooseReason')}</option>
            {REASONS.map((code) => (
              <option key={code} value={code}>
                {t(`otp.reason.${code}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          {t('otp.note')}
          <input
            type="text"
            autoComplete="off"
            maxLength={500}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        <button type="submit" className="primary" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('entry.continue')}
        </button>
      </form>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

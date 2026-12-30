import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';

const NOTE_MAX = 500; // the API's limit

/** Say no, with a note for the guard if wanted. */
export default function Reject({ busy, error, onDecide, onBack }) {
  const { t } = useLanguage();
  const [note, setNote] = useState('');

  function send() {
    // The API refuses control characters, which a pasted text can hold, except for new lines.
    const clean = note.replace(/\p{Cc}/gu, (char) => (char === '\n' ? char : ' ')).trim();
    onDecide('reject', clean ? { note: clean } : {});
  }

  return (
    <Screen title={t('hostlink.reject')} error={error}>
      <div className="card">
        <label className="field">
          {t('entry.optional', { label: t('hostlink.note') })}
          <textarea
            rows={3}
            maxLength={NOTE_MAX}
            autoComplete="off"
            value={note}
            disabled={busy}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
      </div>
      <button type="button" className="danger" disabled={busy} onClick={send}>
        {busy ? t('common.wait') : t('hostlink.reject')}
      </button>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

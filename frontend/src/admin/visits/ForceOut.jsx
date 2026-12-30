import { useEffect, useId, useRef } from 'react';

import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';

const REASONS = ['left_unseen', 'otp_not_possible', 'duplicate_entry', 'other'];
const NOTE_LENGTH = 500;

/** No key until it is sent. Kept in memory only: a note can say anything about a person. */
export const NEW_FORCE_OUT = { open: false, reason: '', note: '', key: null };

/**
 * Asks why, before a visit is closed without the visitor. The draft is the caller's, so Cancel
 * loses nothing that was typed.
 */
export default function ForceOut({ visit, draft, busy, error, onChange, onSend }) {
  const { t, tError } = useLanguage();
  const { clock } = useAdmin();
  const asked = useRef(null);
  const counter = useId();
  useEffect(() => asked.current.focus(), []);
  const { reason, note } = draft;
  const complete = reason !== '' && note.trim() !== '';
  // Another reason or note is another request, so it needs a key of its own.
  const edit = (change) => onChange({ ...change, key: null });

  return (
    <form
      className="notice ask"
      autoComplete="off"
      onSubmit={(event) => {
        event.preventDefault();
        if (complete && !busy) onSend();
      }}
    >
      <p ref={asked} tabIndex={-1}>
        {t('admin.force.ask', {
          name: visit.visitor_name,
          time: clock.formatTime(visit.check_in_at),
        })}
      </p>
      <p className="notice wait">{t('admin.force.warning')}</p>
      <label className="field">
        {t('otp.reason')}
        <select
          value={reason}
          disabled={busy}
          onChange={(event) => edit({ reason: event.target.value })}
        >
          <option value="">{t('otp.chooseReason')}</option>
          {REASONS.map((code) => (
            <option key={code} value={code}>
              {t(`force.reason.${code}`)}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        {t('otp.note')}
        <textarea
          rows={3}
          maxLength={NOTE_LENGTH}
          aria-describedby={counter}
          value={note}
          disabled={busy}
          onChange={(event) => edit({ note: event.target.value })}
        />
      </label>
      <p id={counter} className="hint">
        {t('admin.force.noteLength', { count: note.length, most: NOTE_LENGTH })}
      </p>
      <div role="alert" className="alert">
        {error && <p>{tError(error)}</p>}
      </div>
      <div className="actions">
        <button type="submit" className="danger" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('force.submit')}
        </button>
        <button type="button" disabled={busy} onClick={() => onChange({ open: false })}>
          {t('common.cancel')}
        </button>
      </div>
    </form>
  );
}

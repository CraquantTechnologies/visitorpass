import { sendSignedIn } from '../../api/session.js';
import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import VisitSummary from '../VisitSummary.jsx';

const REASONS = ['left_unseen', 'otp_not_possible', 'duplicate_entry', 'other'];
const CLOSED = new Set(['visit_not_open', 'visit_not_found']);
const KEY_SPENT = new Set(['idempotency_key_reused', 'idempotency_key_expired']);

/** Close a visit without the visitor. It never asks for a code and always has a reason. */
export default function ForceOut({ force, update, onBack, onNoShift, onDone, onClosedBefore }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction();
  const { visit, reason, note } = force;
  const noteNeeded = reason === 'other';
  const complete = reason !== '' && (!noteNeeded || note.trim() !== '');

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    run(
      async () => {
        await sendSignedIn(`/visits/${visit.visit_id}/force-out`, {
          method: 'POST',
          body: { reason_code: reason, note: note.trim() || null },
          headers: { 'Idempotency-Key': force.key },
        });
        onDone();
      },
      (failure) => {
        if (failure === 'no_open_shift') onNoShift(failure);
        else if (CLOSED.has(failure)) onClosedBefore(failure);
        else if (KEY_SPENT.has(failure)) onClosedBefore('visit_maybe_closed');
        else return false;
        return true;
      },
    );
  }

  const noteLabel = t('otp.note');
  return (
    <Screen title={t('force.title')} error={error}>
      <div className="card">
        <VisitSummary visit={visit} />
      </div>
      <p>{t('force.help')}</p>
      <form onSubmit={submit} autoComplete="off">
        <label className="field">
          {t('otp.reason')}
          <select
            value={reason}
            disabled={busy}
            onChange={(event) => update({ reason: event.target.value })}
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
          {noteNeeded ? noteLabel : t('entry.optional', { label: noteLabel })}
          <input
            type="text"
            autoComplete="off"
            maxLength={500}
            value={note}
            disabled={busy}
            onChange={(event) => update({ note: event.target.value })}
          />
        </label>
        <button type="submit" className="primary" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('force.submit')}
        </button>
      </form>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

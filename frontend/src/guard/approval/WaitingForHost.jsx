import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import ApprovalPanel, { ApprovalState } from './ApprovalPanel.jsx';
import { useApproval } from './useApproval.js';
import { useApprovals } from './useApprovals.js';

const STATES = ['pending', 'approved', 'approved_from', 'rejected', 'expired'];

/** Who is waiting and for whom. Never a mobile. */
function RequestSummary({ line }) {
  const { t, formatTime } = useLanguage();
  return (
    <>
      <strong>{line.visitor_name}</strong>
      {line.visitor_company && <small>{line.visitor_company}</small>}
      <small>
        {line.gate_name} · <time dateTime={line.requested_at}>{formatTime(line.requested_at)}</time>
      </small>
      <small>
        {t('out.host')}: {line.host_name}
      </small>
    </>
  );
}

/** One request, refreshing itself until the host answers. */
function OneRequest({ line, onBack }) {
  const { t } = useLanguage();
  const asked = useApproval(line.visit_id);
  return (
    <Screen title={t('approval.title')} error={asked.error}>
      <div className="card">
        <RequestSummary line={line} />
      </div>
      <ApprovalPanel asked={asked} />
      <button type="button" className="primary" onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

/** The requests to hosts for visitors still inside the guard's own site (docs/decisions/0012). */
export default function WaitingForHost({ draft, setTask, onHome }) {
  const { t, formatTime } = useLanguage();
  const { state, open } = draft;
  const { list, error, busy, refresh, loadMore } = useApprovals(state, open !== null);

  const update = (patch) =>
    setTask((current) => (current?.key === draft.key ? { ...current, ...patch } : current));

  if (open !== null) {
    const back = () => {
      update({ open: null });
      refresh();
    };
    return <OneRequest key={open.visit_id} line={open} onBack={back} />;
  }

  return (
    <Screen title={t('home.waiting')} error={error}>
      <div className="pair">
        <button type="button" onClick={onHome}>
          {t('common.back')}
        </button>
        <button type="button" disabled={busy} onClick={refresh}>
          {busy ? t('common.wait') : t('onSite.refresh')}
        </button>
      </div>
      <label className="field">
        {t('waiting.show')}
        <select value={state} onChange={(event) => update({ state: event.target.value })}>
          {STATES.map((name) => (
            <option key={name} value={name}>
              {t(`waiting.show.${name}`)}
            </option>
          ))}
        </select>
      </label>
      {list && (
        <>
          <p className="hint">{t('onSite.updated', { time: formatTime(list.updatedAt) })}</p>
          {list.approvals.length === 0 && <p>{t('waiting.empty')}</p>}
          <ul className="people">
            {list.approvals.map((line) => (
              <li key={line.visit_id} className="card">
                <RequestSummary line={line} />
                <ApprovalState approval={line} />
                <button
                  type="button"
                  aria-label={`${t('waiting.open')}: ${line.visitor_name}`}
                  onClick={() => update({ open: line })}
                >
                  {t('waiting.open')}
                </button>
              </li>
            ))}
          </ul>
          {list.nextCursor && (
            <button type="button" className="primary" disabled={busy} onClick={loadMore}>
              {busy ? t('common.wait') : t('onSite.more')}
            </button>
          )}
        </>
      )}
    </Screen>
  );
}

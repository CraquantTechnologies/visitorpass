import { useState } from 'react';

import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import VisitSummary from '../VisitSummary.jsx';
import { newForceOut } from './draft.js';
import ForceOut from './ForceOut.jsx';
import { useOnSite } from './useOnSite.js';

/** Everyone inside the guard's own site (docs/decisions/0011). */
export default function WhoIsInside({ draft, setTask, onNoShift, onHome }) {
  const { t, formatTime } = useLanguage();
  const { force, notice, forcedOut } = draft;
  // Paused, so that nothing moves under a guard who is filling in a force-out.
  const { list, error, busy, refresh, loadMore, remove } = useOnSite(force !== null);
  const [name, setName] = useState('');

  const update = (patch) =>
    setTask((current) => (current?.key === draft.key ? { ...current, ...patch } : current));

  if (force !== null) {
    const close = (patch) => {
      update({ force: null, ...patch });
      refresh();
    };
    return (
      <ForceOut
        key={force.key}
        force={force}
        update={(patch) => update({ force: { ...force, ...patch } })}
        onBack={() => close()}
        onNoShift={onNoShift}
        onDone={() => {
          remove(force.visit.visit_id);
          close({ forcedOut: force.visit.visitor_name });
        }}
        onClosedBefore={(code) => close({ notice: code })}
      />
    );
  }

  const wanted = name.trim().toLowerCase();
  const shown = (list?.visits ?? []).filter((visit) =>
    visit.visitor_name.toLowerCase().includes(wanted),
  );

  return (
    <Screen title={t('home.inside')} error={notice ?? error}>
      <p role="status">{forcedOut && t('force.done', { name: forcedOut })}</p>
      <div className="pair">
        <button type="button" onClick={onHome}>
          {t('common.back')}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            update({ notice: null, forcedOut: null });
            refresh();
          }}
        >
          {busy ? t('common.wait') : t('onSite.refresh')}
        </button>
      </div>
      {list && (
        <>
          <p>
            <strong>{t('onSite.total', { count: list.total })}</strong>
            <br />
            <span className="hint">
              {t('onSite.updated', { time: formatTime(list.updatedAt) })}
            </span>
          </p>
          {list.total > 0 && (
            <label className="field">
              {t('onSite.filter')}
              <input
                type="text"
                autoComplete="off"
                maxLength={100}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
          )}
          {list.nextCursor && (
            <p className="notice">
              {t('onSite.partial', { shown: list.visits.length, total: list.total })}
            </p>
          )}
          {list.visits.length === 0 && <p>{t('onSite.empty')}</p>}
          {list.visits.length > 0 && shown.length === 0 && <p>{t('onSite.noMatch')}</p>}
          <ul className="people">
            {shown.map((visit) => (
              <li key={visit.visit_id} className="card">
                <VisitSummary visit={visit} />
                <button
                  type="button"
                  aria-label={`${t('force.title')}: ${visit.visitor_name}`}
                  onClick={() =>
                    update({ force: newForceOut(visit), notice: null, forcedOut: null })
                  }
                >
                  {t('force.title')}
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

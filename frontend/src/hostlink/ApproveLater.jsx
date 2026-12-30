import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import { isAllowed, minutesFrom, nextClockTime } from './times.js';

const PRESETS = [30, 60, 120]; // minutes

/** Choose from when the visitor may come in, see it in words, then send it. */
export default function ApproveLater({ busy, error, setError, onDecide, onBack }) {
  const { t, formatDayTime } = useLanguage();
  const [chosen, setChosen] = useState(null); // { preset, clock, time }; time is null if refused

  function choose(next) {
    setError(null);
    setChosen(next);
  }

  function send() {
    // The page may have been open for a while.
    if (isAllowed(chosen.time)) {
      onDecide('approve_from', { approve_from: chosen.time.toISOString() });
    } else {
      setChosen(null);
      setError('approve_from_invalid');
    }
  }

  return (
    <Screen title={t('hostlink.later')} error={error}>
      <div className="card">
        {PRESETS.map((minutes) => (
          <button
            key={minutes}
            type="button"
            aria-pressed={chosen?.preset === minutes}
            disabled={busy}
            onClick={() => choose({ preset: minutes, clock: '', time: minutesFrom(minutes) })}
          >
            {t(`hostlink.later.${minutes}`)}
          </button>
        ))}
        <label className="field">
          {t('hostlink.later.pick')}
          <input
            type="time"
            value={chosen?.clock ?? ''}
            disabled={busy}
            onChange={({ target: { value } }) =>
              choose(value ? { preset: null, clock: value, time: nextClockTime(value) } : null)
            }
          />
        </label>
        <p role="status">
          {chosen?.time && (
            <strong>{t('hostlink.answer.approved_from', { time: formatDayTime(chosen.time) })}</strong>
          )}
          {chosen && !chosen.time && t('hostlink.later.isNow')}
        </p>
      </div>
      <button type="button" className="primary" disabled={busy || !chosen?.time} onClick={send}>
        {busy ? t('common.wait') : t('hostlink.later.send')}
      </button>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
    </Screen>
  );
}

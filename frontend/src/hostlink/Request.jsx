import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import ApproveLater from './ApproveLater.jsx';
import Reject from './Reject.jsx';

/** Who is at the gate, and the host's three answers. onDecide(decision, extra) sends one. */
export default function Request({ view, busy, error, setError, onDecide }) {
  const { t, formatWaitTime } = useLanguage();
  const [step, setStep] = useState(null); // null, later or reject

  const go = (next) => {
    setError(null);
    setStep(next);
  };
  const common = { busy, error, setError, onDecide, onBack: () => go(null) };
  if (step === 'later') return <ApproveLater {...common} />;
  if (step === 'reject') return <Reject {...common} />;

  const facts = [
    ['pass.name', view.visitor_name],
    ['details.company', view.visitor_company],
    ['details.purpose', view.purpose],
    ['hostlink.site', view.site_name],
    ['home.gate', view.gate_name],
  ];
  return (
    <Screen title={t('hostlink.title')} error={error}>
      <dl>
        {facts.map(
          ([label, value]) =>
            value && (
              <div key={label}>
                <dt>{t(label)}</dt>
                <dd>{value}</dd>
              </div>
            ),
        )}
        <dt>{t('hostlink.requestedAt')}</dt>
        <dd>
          <time dateTime={view.requested_at}>{formatWaitTime(view.requested_at)}</time>
        </dd>
      </dl>
      <p className="notice">
        {t('hostlink.validUntil', { time: formatWaitTime(view.expires_at) })}
      </p>
      <button
        type="button"
        className="primary"
        disabled={busy}
        onClick={() => onDecide('approve')}
      >
        {busy ? t('common.wait') : t('hostlink.approve')}
      </button>
      <button type="button" disabled={busy} onClick={() => go('later')}>
        {t('hostlink.later')}
      </button>
      <button type="button" disabled={busy} onClick={() => go('reject')}>
        {t('hostlink.reject')}
      </button>
    </Screen>
  );
}

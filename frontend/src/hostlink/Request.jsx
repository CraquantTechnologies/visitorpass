import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import Icon from '../ui/Icon.jsx';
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
    ['details.purpose', view.purpose],
    ['hostlink.site', view.site_name],
    ['home.gate', view.gate_name],
  ];
  return (
    <Screen title={t('hostlink.title')} error={error}>
      <div className="ticket">
        <div className="holder">
          <strong>{view.visitor_name}</strong>
          {view.visitor_company && <small>{view.visitor_company}</small>}
        </div>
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
          <div>
            <dt>{t('hostlink.requestedAt')}</dt>
            <dd>
              <time dateTime={view.requested_at}>{formatWaitTime(view.requested_at)}</time>
            </dd>
          </div>
        </dl>
      </div>
      <p className="notice">
        <Icon name="clock" />
        <span>{t('hostlink.validUntil', { time: formatWaitTime(view.expires_at) })}</span>
      </p>
      <button
        type="button"
        className="primary big"
        disabled={busy}
        onClick={() => onDecide('approve')}
      >
        <Icon name="check" />
        {busy ? t('common.wait') : t('hostlink.approve')}
      </button>
      <button type="button" disabled={busy} onClick={() => go('later')}>
        <Icon name="clock" />
        {t('hostlink.later')}
      </button>
      <button
        type="button"
        className="danger-text"
        disabled={busy}
        onClick={() => go('reject')}
      >
        <Icon name="cross" />
        {t('hostlink.reject')}
      </button>
    </Screen>
  );
}

import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';

export default function CheckedOut({ draft, gateName, onResume, onNext, onHome }) {
  const { t, formatTime } = useLanguage();
  const time = draft.closed.check_out_at;
  return (
    <Screen title={t('out.title')}>
      <p className="checked-in">{t('out.done')}</p>
      <dl>
        <dt>{t('details.name')}</dt>
        <dd>{draft.visit.visitor_name}</dd>
        <dt>{t('out.exitGate')}</dt>
        <dd>{gateName}</dd>
        <dt>{t('pass.time')}</dt>
        <dd>
          <time dateTime={time}>{formatTime(time)}</time>
        </dd>
      </dl>
      {onResume && (
        <button type="button" className="primary" onClick={onResume}>
          {t('out.resume')}
        </button>
      )}
      <button type="button" className={onResume ? '' : 'primary'} onClick={onNext}>
        {t('out.another')}
      </button>
      <button type="button" onClick={onHome}>
        {t('pass.home')}
      </button>
    </Screen>
  );
}

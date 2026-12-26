import { useLanguage } from '../i18n/context.js';
import Screen from './Screen.jsx';
import SignOutButton from './SignOutButton.jsx';

export default function Home({ status, onNewVisitor, onCheckOut, onInside, onWaiting, onSignedOut }) {
  const { t, formatTime } = useLanguage();
  return (
    <Screen title={t('home.title')}>
      <button type="button" className="primary" onClick={onNewVisitor}>
        {t('home.newVisitor')}
      </button>
      <button type="button" onClick={onCheckOut}>
        {t('home.checkOut')}
      </button>
      <button type="button" onClick={onInside}>
        {t('home.inside')}
      </button>
      <button type="button" onClick={onWaiting}>
        {t('home.waiting')}
      </button>
      <dl>
        <dt>{t('home.guard')}</dt>
        <dd>{status.name}</dd>
        <dt>{t('home.gate')}</dt>
        <dd>{status.shift.gate_name}</dd>
        <dt>{t('home.shiftStart')}</dt>
        <dd>
          <time dateTime={status.shift.started_at}>{formatTime(status.shift.started_at)}</time>
        </dd>
      </dl>
      <SignOutButton label={t('home.endShift')} onSignedOut={onSignedOut} />
    </Screen>
  );
}

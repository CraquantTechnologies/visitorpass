import { useLanguage } from '../i18n/context.js';
import Icon from '../ui/Icon.jsx';
import Screen from './Screen.jsx';
import SignOutButton from './SignOutButton.jsx';

export default function Home({ status, onNewVisitor, onCheckOut, onInside, onWaiting, onSignedOut }) {
  const { t, formatTime } = useLanguage();
  return (
    <Screen title={t('home.title')}>
      <button type="button" className="primary big" onClick={onNewVisitor}>
        <Icon name="add" />
        {t('home.newVisitor')}
      </button>
      <button type="button" className="row" onClick={onCheckOut}>
        <Icon name="leave" />
        {t('home.checkOut')}
      </button>
      <button type="button" className="row" onClick={onInside}>
        <Icon name="people" />
        {t('home.inside')}
      </button>
      <button type="button" className="row" onClick={onWaiting}>
        <Icon name="clock" />
        {t('home.waiting')}
      </button>
      <dl className="card">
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

import { useLanguage } from '../i18n/context.js';
import Screen from './Screen.jsx';
import SignOutButton from './SignOutButton.jsx';

/** Placeholder until the check-in screens of slice 3. */
export default function Home({ status, onSignedOut }) {
  const { t, formatTime } = useLanguage();
  return (
    <Screen title={t('home.title')}>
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
      <SignOutButton label={t('home.endShift')} className="primary" onSignedOut={onSignedOut} />
    </Screen>
  );
}

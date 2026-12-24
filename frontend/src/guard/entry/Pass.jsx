import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import PhotoPreview from './PhotoPreview.jsx';

export default function Pass({ entry, gateName, onNext, onHome }) {
  const { t, formatTime } = useLanguage();
  const time = entry.visit.check_in_at;
  return (
    <Screen title={t('pass.title')}>
      <p className="checked-in">{t('pass.checkedIn')}</p>
      <PhotoPreview photo={entry.photo} className="photo small" />
      <dl>
        <dt>{t('pass.name')}</dt>
        <dd>{entry.form.name.trim()}</dd>
        <dt>{t('home.gate')}</dt>
        <dd>{gateName}</dd>
        <dt>{t('pass.time')}</dt>
        <dd>
          <time dateTime={time}>{formatTime(time)}</time>
        </dd>
      </dl>
      <button type="button" className="primary" onClick={onNext}>
        {t('pass.next')}
      </button>
      <button type="button" onClick={onHome}>
        {t('pass.home')}
      </button>
    </Screen>
  );
}

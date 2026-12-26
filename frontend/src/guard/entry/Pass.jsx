import { useLanguage } from '../../i18n/context.js';
import ApprovalPanel from '../approval/ApprovalPanel.jsx';
import { useApproval } from '../approval/useApproval.js';
import Screen from '../Screen.jsx';
import PhotoPreview from './PhotoPreview.jsx';

/** The visitor is checked in, whatever the host says (docs/decisions/0012). */
export default function Pass({ entry, gateName, onNext, onHome }) {
  const { t, formatTime } = useLanguage();
  // The reply to the check-in does not hold the approval.
  const asked = useApproval(entry.host ? entry.visit.id : null);
  const time = entry.visit.check_in_at;
  return (
    <Screen title={t('pass.title')} error={asked.error}>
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
        {entry.host && (
          <>
            <dt>{t('out.host')}</dt>
            <dd>{entry.host.name}</dd>
          </>
        )}
      </dl>
      {entry.host && <ApprovalPanel asked={asked} />}
      <button type="button" className="primary" onClick={onNext}>
        {t('pass.next')}
      </button>
      <button type="button" onClick={onHome}>
        {t('pass.home')}
      </button>
    </Screen>
  );
}

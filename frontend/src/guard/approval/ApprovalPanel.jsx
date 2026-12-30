import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';

const ICONS = {
  pending: 'clock',
  approved: 'check',
  approved_from: 'clock',
  rejected: 'cross',
  expired: 'clock',
};

/** The state of a request in words. Also on the cards of the list. */
export function ApprovalState({ approval }) {
  const { t, formatWaitTime } = useLanguage();
  const time = approval.state === 'approved_from' ? formatWaitTime(approval.approve_from) : '';
  return (
    <strong className={`answer ${approval.state}`}>
      {approval.state in ICONS && <Icon name={ICONS[approval.state]} />}
      <span>{t(`approval.state.${approval.state}`, { time })}</span>
    </strong>
  );
}

/**
 * The host's answer, for the guard's information: nothing here changes the visit. asked comes from
 * useApproval; its error is shown by the screen around this panel.
 */
export default function ApprovalPanel({ asked }) {
  const { t } = useLanguage();
  const { approval, error, sending, resent, resend, canResend } = asked;
  const undecided = approval?.state === 'pending' || approval?.state === 'expired';
  return (
    <>
      {/* Announced by a screen reader when the answer arrives. */}
      <div role="status">
        {approval === null && !error && <p>{t('common.wait')}</p>}
        {approval && <ApprovalState approval={approval} />}
        {approval?.note && <p>{t('approval.note', { note: approval.note })}</p>}
        {undecided && approval.sms_status && <p>{t(`approval.sms.${approval.sms_status}`)}</p>}
        {undecided && resent && <p>{t('approval.resent')}</p>}
      </div>
      {approval && approval.state !== 'approved' && (
        <p className="hint">{t('approval.youDecide')}</p>
      )}
      {canResend && (
        <button type="button" disabled={sending} onClick={resend}>
          {sending ? t('common.wait') : t('approval.resend')}
        </button>
      )}
    </>
  );
}

import { useLanguage } from '../../i18n/context.js';
import ApprovalPanel from '../approval/ApprovalPanel.jsx';
import { useApproval } from '../approval/useApproval.js';
import Icon from '../../ui/Icon.jsx';
import Screen from '../Screen.jsx';
import Ticket, { TicketFact } from '../Ticket.jsx';
import PhotoPreview from './PhotoPreview.jsx';

/** The number as it was typed, but only its end: others can see the pass. */
const lastDigits = (mobile) => `•••• ${mobile.replace(/\P{Nd}/gu, '').slice(-4)}`;

/**
 * The visitor is checked in, whatever the host says (docs/decisions/0012). What it shows is the
 * entry in memory, which goes with the next visitor.
 */
export default function Pass({ entry, gateName, onNext, onHome }) {
  const { t, formatTime } = useLanguage();
  // The reply to the check-in does not hold the approval.
  const asked = useApproval(entry.host ? entry.visit.id : null);
  const time = entry.visit.check_in_at;
  return (
    <Screen title={t('pass.title')} error={asked.error}>
      <p className="done">
        <Icon name="check" />
        {t('pass.checkedIn')}
      </p>
      <Ticket
        photo={<PhotoPreview photo={entry.photo} className="photo small" />}
        name={entry.form.name.trim()}
        company={entry.form.company.trim()}
        state="inside"
      >
        {entry.host && <TicketFact label={t('out.host')}>{entry.host.name}</TicketFact>}
        <TicketFact label={t('details.purpose')}>{entry.form.purpose.trim()}</TicketFact>
        <TicketFact label={t('pass.mobile')}>{lastDigits(entry.mobile)}</TicketFact>
        <TicketFact label={t('pass.checkInTime')}>
          <time dateTime={time}>{formatTime(time)}</time>
        </TicketFact>
        <TicketFact label={t('home.gate')}>{gateName}</TicketFact>
      </Ticket>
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

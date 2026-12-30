import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import Screen from '../Screen.jsx';
import Ticket, { TicketFact } from '../Ticket.jsx';

export default function CheckedOut({ draft, gateName, onResume, onNext, onHome }) {
  const { t, formatTime } = useLanguage();
  const time = draft.closed.check_out_at;
  return (
    <Screen title={t('out.title')}>
      <p className="done">
        <Icon name="check" />
        {t('out.done')}
      </p>
      <Ticket name={draft.visit.visitor_name} company={draft.visit.visitor_company} state="left">
        <TicketFact label={t('out.exitGate')}>{gateName}</TicketFact>
        <TicketFact label={t('pass.time')}>
          <time dateTime={time}>{formatTime(time)}</time>
        </TicketFact>
      </Ticket>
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

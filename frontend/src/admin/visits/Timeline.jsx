import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';

const LOOKS = ['visit.viewed', 'photo.viewed'];
// The server sends no more than this many looks (app/services/admin_visits.py).
const LOOKS_SHOWN = 20;

/** What happened to the visit and who looked at it, the oldest first, from the audit trail. */
export default function Timeline({ events }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const looks = events.filter((event) => LOOKS.includes(event.action)).length;

  function what({ action, payload }) {
    const key = `admin.event.${action}`;
    const text = t(key);
    if (action === 'photo.viewed' && payload.photo) return t(`${key}.${payload.photo}`);
    return text === key ? action : text; // an event newer than this app
  }

  return (
    <>
      {looks >= LOOKS_SHOWN && (
        <p className="hint">{t('admin.timeline.looks', { count: LOOKS_SHOWN })}</p>
      )}
      <ol className="timeline">
        {events.map((event) => (
          <li key={event.seq}>
            <strong>{what(event)}</strong>
            <small>
              <time dateTime={event.occurred_at}>{clock.formatTime(event.occurred_at)}</time>
              {' · '}
              {event.actor_name
                ? `${event.actor_name} (${t(`admin.actor.${event.actor_type}`)})`
                : t(`admin.actor.${event.actor_type}`)}
            </small>
          </li>
        ))}
      </ol>
    </>
  );
}

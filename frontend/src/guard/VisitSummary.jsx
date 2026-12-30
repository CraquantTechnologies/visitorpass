import { useLanguage } from '../i18n/context.js';
import Badge from './Badge.jsx';

/** Who is inside, in a few lines. Never the mobile. */
export default function VisitSummary({ visit }) {
  const { t, formatTime } = useLanguage();
  const what = [visit.visitor_company, t(`details.type.${visit.visitor_type}`)];
  return (
    <>
      <strong>{visit.visitor_name}</strong>
      <small>{what.filter(Boolean).join(' · ')}</small>
      <small>
        {visit.gate_name} · <time dateTime={visit.check_in_at}>{formatTime(visit.check_in_at)}</time>
      </small>
      <Badge state="inside" />
    </>
  );
}

import { useLanguage } from '../../i18n/context.js';
import { RowTable, Time } from '../ListParts.jsx';
import OpenVisit from '../OpenVisit.jsx';
import Status from '../Status.jsx';

/** The requests to hosts, the newest first. */
export default function Approvals({ rows }) {
  const { t } = useLanguage();
  const took = (minutes) =>
    minutes !== null &&
    t('out.duration', { hours: Math.floor(minutes / 60), minutes: minutes % 60 });
  return (
    <RowTable
      rows={rows}
      keyOf={(row) => row.visit_id}
      columns={[
        [t('admin.visit.asked'), (row) => <Time at={row.requested_at} />],
        [t('admin.visits.approval'), (row) => <Status of={row.state}>{t(`admin.approval.${row.state}`)}</Status>],
        [t('admin.visits.host'), (row) => row.host_name],
        [t('admin.visit.guard'), (row) => row.guard_name],
        [t('admin.filters.site'), (row) => row.site_name],
        [t('admin.visit.answered'), (row) => row.decided_at && <Time at={row.decided_at} />],
        [t('admin.reports.took'), (row) => took(row.minutes_to_answer)],
        [t('admin.visit.title'), (row) => <OpenVisit id={row.visit_id} at={row.requested_at} />],
      ]}
    />
  );
}

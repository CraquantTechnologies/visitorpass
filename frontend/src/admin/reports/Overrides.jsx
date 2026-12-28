import { useLanguage } from '../../i18n/context.js';
import { RowTable, Time } from '../ListParts.jsx';
import OpenVisit from '../OpenVisit.jsx';

/** Entries and exits without the OTP, the newest first. The notes are typed by the guards. */
export default function Overrides({ rows }) {
  const { t } = useLanguage();
  return (
    <RowTable
      rows={rows}
      keyOf={(row) => `${row.visit_id} ${row.which}`}
      columns={[
        [t('admin.reports.at'), (row) => <Time at={row.at} />],
        [t('admin.reports.which'), (row) => t(`admin.visit.${row.which}`)],
        [t('admin.reports.reason'), (row) => t(`otp.reason.${row.reason}`)],
        [t('admin.reports.note'), (row) => row.note],
        [t('admin.visit.guard'), (row) => row.guard_name],
        [t('admin.filters.site'), (row) => row.site_name],
        [t('admin.reports.photo'), (row) => t(`admin.reports.photo.${row.has_photo}`)],
        [t('admin.visit.title'), (row) => <OpenVisit id={row.visit_id} at={row.at} />],
      ]}
    />
  );
}

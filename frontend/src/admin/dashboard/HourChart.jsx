import { useLanguage } from '../../i18n/context.js';
import { formatCount } from '../numbers.js';

const hourText = (hour) => `${String(hour).padStart(2, '0')}:00`;

/** Check-ins of each hour, as a table: the bars only show what the numbers beside them say. */
export default function HourChart({ counts }) {
  const { t } = useLanguage();
  const most = Math.max(...counts, 1);
  return (
    <table className="hours">
      <caption>{t('admin.dashboard.byHour')}</caption>
      <thead className="visually-hidden">
        <tr>
          <th scope="col">{t('admin.dashboard.hour')}</th>
          <th scope="col">{t('admin.dashboard.checkIns')}</th>
        </tr>
      </thead>
      <tbody>
        {counts.map((count, hour) => (
          <tr key={hour}>
            <th scope="row">{hourText(hour)}</th>
            <td>
              <span className="track">
                {count > 0 && <span className="bar" style={{ width: `${(count / most) * 100}%` }} />}
                <span className={count > 0 ? 'count' : 'count none'}>{formatCount(count)}</span>
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

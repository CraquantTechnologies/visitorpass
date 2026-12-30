import { Link } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import { addDays } from '../clock.js';
import { useAdmin } from '../context.js';
import { REGISTER_DAYS } from '../filters.js';
import { formatCount } from '../numbers.js';
import { useLoad } from '../useLoad.js';
import HourChart from './HourChart.jsx';

/** Today in numbers, for one site or all. It changes only with Refresh. */
export default function Dashboard({ site }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const query = site ? `?site_id=${encodeURIComponent(site)}` : '';
  const { data, busy, error, reload } = useLoad(() =>
    adminSession.sendSignedIn(`/admin/dashboard${query}`),
  );

  return (
    <Screen title={t('admin.dashboard.title')} error={error}>
      <div className="actions">
        <button type="button" disabled={busy} onClick={reload}>
          {error ? t('common.retry') : t('onSite.refresh')}
        </button>
      </div>
      <p role="status">
        {busy && t('common.wait')}
        {!busy && data && t('onSite.updated', { time: clock.formatClock(data.as_of) })}
      </p>
      {data && (
        <>
          <Numbers data={data} site={site} />
          <HourChart counts={data.by_hour} />
        </>
      )}
    </Screen>
  );
}

const ICONS = {
  visits_today: 'people',
  inside_now: 'person',
  check_outs_today: 'leave',
  forced_outs_today: 'cross',
  pending_approvals: 'clock',
  overrides_today: 'next',
};

function Numbers({ data, site }) {
  const { t } = useLanguage();
  // The same rows as each number counts. The register goes by the check-in, so it has no list of
  // today's check-outs.
  const to = (pathname, from, filters) => ({
    pathname,
    search: String(new URLSearchParams({ from, to: data.day, ...(site && { site }), ...filters })),
  });
  const longAgo = addDays(data.day, 1 - REGISTER_DAYS);
  const tiles = [
    ['visits_today', to('/admin/visits', data.day)],
    ['inside_now', to('/admin/visits', longAgo, { status: 'inside' })],
    ['check_outs_today'],
    ['forced_outs_today'],
    ['pending_approvals', to('/admin/visits', longAgo, { status: 'inside', approval: 'pending' })],
    ['overrides_today', to('/admin/reports/overrides', data.day)],
  ];
  return (
    <dl className="tiles">
      {tiles.map(([name, link]) => (
        <div key={name}>
          <dt>
            <Icon name={ICONS[name]} />
            {t(`admin.dashboard.${name}`)}
          </dt>
          <dd>
            {link ? <Link to={link}>{formatCount(data[name])}</Link> : formatCount(data[name])}
          </dd>
        </div>
      ))}
    </dl>
  );
}

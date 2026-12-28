import { NavLink, useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import DayFilters from '../DayFilters.jsx';
import { ANSWERS, readChoices, REASONS, reportProblem, toAddress } from '../filters.js';
import { ListStatus, MoreButton, RefreshButton } from '../ListParts.jsx';
import { formatCount } from '../numbers.js';
import { useFiltered } from '../usePages.js';
import Approvals from './Approvals.jsx';
import Overrides from './Overrides.jsx';

// name is the choice's name in the address and in the request; text is the prefix of its texts.
const KINDS = {
  approvals: { name: 'state', values: ANSWERS, text: 'admin.approval', Rows: Approvals },
  overrides: { name: 'reason', values: REASONS, text: 'otp.reason', Rows: Overrides },
};

/** One of the two reports: the counts over all the days, and the rows behind them. */
export default function Reports({ kind, pages }) {
  const { t } = useLanguage();
  const admin = useAdmin();
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const { name, values, text, Rows } = KINDS[kind];

  const filters = readChoices(new URLSearchParams(search), admin, { [name]: values });
  const toRequest = (wanted) => ({
    date_from: wanted.from,
    date_to: wanted.to,
    ...(wanted.site && { site_id: wanted.site }),
    ...(wanted[name] && { [name]: wanted[name] }),
  });
  const shown = useFiltered(pages, toRequest(filters), reportProblem(filters));
  const { list } = shown;

  function apply(changed) {
    if (shown.isSame(toRequest(changed))) shown.refresh();
    else navigate({ pathname, search: toAddress(changed, admin.clock) });
  }

  return (
    <Screen title={t(`admin.reports.${kind}`)} error={shown.error}>
      <nav className="tabs" aria-label={t('admin.nav.reports')}>
        {Object.keys(KINDS).map((tab) => (
          <NavLink
            key={tab}
            to={{
              pathname: `/admin/reports/${tab}`,
              // The days and the site stay; the answer or reason belongs to one report.
              search: toAddress({ from: filters.from, to: filters.to, site: filters.site }, admin.clock),
            }}
          >
            {t(`admin.reports.${tab}`)}
          </NavLink>
        ))}
      </nav>
      <DayFilters
        key={toAddress(filters, admin.clock)}
        filters={filters}
        choices={[
          {
            name,
            label: t(`admin.reports.${name}`),
            options: values.map((value) => [value, t(`${text}.${value}`)]),
          },
        ]}
        submit={t('admin.reports.apply')}
        onApply={apply}
        onClear={() => navigate({ pathname, search: filters.site ? `site=${filters.site}` : '' })}
      />
      <div className="actions">
        <RefreshButton shown={shown} />
      </div>
      <ListStatus shown={shown} empty={t('admin.reports.empty')} />
      {list && (
        <>
          <h2>{t('admin.reports.counts')}</h2>
          {filters[name] && <p className="hint">{t('admin.reports.countsHint')}</p>}
          <dl className="tiles">
            {values.map((value) => (
              <div key={value}>
                <dt>{t(`${text}.${value}`)}</dt>
                <dd>{formatCount(list.counts[value])}</dd>
              </div>
            ))}
          </dl>
          <Rows rows={list.rows} />
        </>
      )}
      <MoreButton shown={shown} />
    </Screen>
  );
}

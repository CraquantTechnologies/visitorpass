import { Link, useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import { useAdmin } from '../context.js';
import { readGuardFilters, toHostAddress } from '../filters.js';
import { lastDigits, stateOf } from '../hosts/hosts.js';
import { ListStatus, MoreButton, RefreshButton, RowTable } from '../ListParts.jsx';
import SearchFilters from '../SearchFilters.jsx';
import Status from '../Status.jsx';
import { useFiltered } from '../usePages.js';
import { siteName } from './guards.js';
import GuardTabs from './GuardTabs.jsx';

const toBody = ({ site, state }, search) => ({
  search: search || undefined,
  site_id: site || undefined,
  active: state ? state === 'active' : undefined,
});

/** The client's guards by name. typed is the search text, kept in memory only. */
export default function Guards({ pages, typed, onTyped }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { pathname, search: address } = useLocation();
  const navigate = useNavigate();
  const filters = readGuardFilters(new URLSearchParams(address), choices);
  const shown = useFiltered(pages, toBody(filters, typed), null);

  function apply(state, search) {
    const changed = { ...filters, state };
    if (shown.isSame(toBody(changed, search))) {
      shown.refresh();
      return;
    }
    onTyped(search);
    navigate({ pathname, search: toHostAddress(changed) });
  }

  function clear() {
    onTyped('');
    navigate({ pathname, search: toHostAddress({ ...filters, state: '' }) });
  }

  return (
    <Screen title={t('admin.guards.title')} error={shown.error}>
      <GuardTabs />
      <p>
        <Link className="button-link" to={{ pathname: '/admin/guards/new', search: address }}>
          <Icon name="add" />
          {t('admin.guards.add')}
        </Link>
      </p>
      <SearchFilters
        kind="guards"
        key={`${filters.site} ${filters.state} ${typed}`}
        state={filters.state}
        typed={typed}
        onApply={apply}
        onClear={clear}
      />
      <div className="actions">
        <RefreshButton shown={shown} />
      </div>
      <ListStatus shown={shown} empty={t('admin.guards.empty')} />
      {shown.list && (
        <RowTable
          rows={shown.list.rows}
          keyOf={(guard) => guard.id}
          columns={[
            [
              t('admin.hosts.name'),
              (guard) => (
                <Link to={{ pathname: `/admin/guards/${guard.id}`, search: address }}>
                  {guard.name}
                </Link>
              ),
            ],
            [t('admin.guards.userCode'), (guard) => guard.user_code],
            [t('admin.guards.site'), (guard) => siteName(t, choices, guard.site_id)],
            [t('admin.hosts.mobile'), (guard) => lastDigits(t, guard)],
            [
              t('admin.hosts.state'),
              (guard) => <Status of={guard.active ? 'active' : 'off'}>{stateOf(t, guard)}</Status>,
            ],
          ]}
        />
      )}
      <MoreButton shown={shown} />
    </Screen>
  );
}

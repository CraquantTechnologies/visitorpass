import { Link, useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import { useAdmin } from '../context.js';
import { readHostFilters, toHostAddress } from '../filters.js';
import { ListStatus, MoreButton, RefreshButton, RowTable } from '../ListParts.jsx';
import SearchFilters from '../SearchFilters.jsx';
import Status from '../Status.jsx';
import { useFiltered } from '../usePages.js';
import { lastDigits, stateOf } from './hosts.js';

const toBody = ({ site, state }, search) => ({
  search: search || undefined,
  site_id: site || undefined,
  active: state ? state === 'active' : undefined,
});

/** The client's hosts by name. typed is the search text, kept in memory only. */
export default function Hosts({ pages, typed, onTyped }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { pathname, search: address } = useLocation();
  const navigate = useNavigate();
  const filters = readHostFilters(new URLSearchParams(address), choices);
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
    navigate({ pathname, search: toHostAddress({ site: filters.site }) });
  }

  return (
    <Screen title={t('admin.hosts.title')} error={shown.error}>
      <p>
        <Link className="button-link" to={{ pathname: '/admin/hosts/new', search: address }}>
          <Icon name="add" />
          {t('admin.hosts.add')}
        </Link>
      </p>
      <SearchFilters
        kind="hosts"
        key={`${toHostAddress(filters)} ${typed}`}
        state={filters.state}
        typed={typed}
        onApply={apply}
        onClear={clear}
      />
      <div className="actions">
        <RefreshButton shown={shown} />
      </div>
      <ListStatus shown={shown} empty={t('admin.hosts.empty')} />
      {shown.list && <Rows hosts={shown.list.rows} />}
      <MoreButton shown={shown} />
    </Screen>
  );
}

function Rows({ hosts }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { search } = useLocation();
  const siteName = ({ site_id: id }) => {
    if (!id) return t('admin.filters.allSites');
    const site = choices.sites.find((one) => one.id === id);
    if (!site) return null; // added since this tab was opened
    return site.active ? site.name : t('admin.filters.inactive', { name: site.name });
  };
  return (
    <RowTable
      rows={hosts}
      keyOf={(host) => host.id}
      columns={[
        [
          t('admin.hosts.name'),
          (host) => <Link to={{ pathname: `/admin/hosts/${host.id}`, search }}>{host.name}</Link>,
        ],
        [t('admin.hosts.department'), (host) => host.department],
        [t('admin.hosts.site'), siteName],
        [t('admin.hosts.mobile'), (host) => lastDigits(t, host)],
        [
          t('admin.hosts.state'),
          (host) => <Status of={host.active ? 'active' : 'off'}>{stateOf(t, host)}</Status>,
        ],
      ]}
    />
  );
}

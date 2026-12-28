import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import Choice from '../Choice.jsx';
import { useAdmin } from '../context.js';
import Field from '../Field.jsx';
import { HOST_STATES, readHostFilters, toHostAddress } from '../filters.js';
import { ListStatus, MoreButton, RefreshButton, RowTable } from '../ListParts.jsx';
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
        <Link to={{ pathname: '/admin/hosts/new', search: address }}>{t('admin.hosts.add')}</Link>
      </p>
      <HostFilters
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

/** Nothing is searched while the admin is still choosing. */
function HostFilters({ state, typed, onApply, onClear }) {
  const { t } = useLanguage();
  const [draft, setDraft] = useState(state);
  const [search, setSearch] = useState(typed);
  return (
    <form
      className="filters"
      onSubmit={(event) => {
        event.preventDefault();
        onApply(draft, search.trim());
      }}
    >
      <Field
        label={t('admin.filters.search')}
        maxLength={100}
        autoComplete="off"
        aria-describedby="host-search-hint"
        value={search}
        onChange={setSearch}
      />
      <p id="host-search-hint" className="hint">
        {t('admin.hosts.searchHint')}
      </p>
      <Choice
        label={t('admin.hosts.state')}
        any={t('admin.hosts.all')}
        value={draft}
        onChange={setDraft}
        options={HOST_STATES.map((name) => [name, t(`admin.hosts.${name}`)])}
      />
      <div className="actions">
        <button type="submit" className="primary">
          {t('admin.hosts.show')}
        </button>
        <button type="button" onClick={onClear}>
          {t('admin.filters.clear')}
        </button>
      </div>
    </form>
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
        [t('admin.hosts.state'), (host) => <span className="status">{stateOf(t, host)}</span>],
      ]}
    />
  );
}

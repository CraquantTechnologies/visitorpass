import { useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import { ACTIONS, ACTORS, ENTITIES, named, whatHappened, whoActed } from '../events.js';
import ExportButton from '../ExportButton.jsx';
import { readChoices, reportProblem, toAddress } from '../filters.js';
import { ListStatus, MoreButton, RefreshButton, RowTable, Time } from '../ListParts.jsx';
import OpenVisit from '../OpenVisit.jsx';
import { useFiltered } from '../usePages.js';
import AuditFilters from './AuditFilters.jsx';
import VerifyChain from './VerifyChain.jsx';

const toBody = (filters, search) => ({
  date_from: filters.from,
  date_to: filters.to,
  site_id: filters.site || undefined,
  action: filters.action || undefined,
  entity_type: filters.about || undefined,
  actor_type: filters.by || undefined,
  actor_id: filters.person || undefined,
  search: search || undefined,
});

/** The audit trail, the newest event first. typed is the search text, kept in memory only. */
export default function Audit({ pages, typed, onTyped }) {
  const { t } = useLanguage();
  const admin = useAdmin();
  const { pathname, search: address } = useLocation();
  const navigate = useNavigate();

  const filters = readChoices(new URLSearchParams(address), admin, {
    action: ACTIONS,
    about: ENTITIES,
    by: ACTORS,
    person: admin.choices.users.map(({ id }) => id),
  });
  const body = toBody(filters, typed);
  const problem = reportProblem(filters);
  const shown = useFiltered(pages, body, problem);

  function apply(changed, search) {
    if (shown.isSame(toBody(changed, search))) {
      shown.refresh();
      return;
    }
    onTyped(search);
    navigate({ pathname, search: toAddress(changed, admin.clock) });
  }

  function clear() {
    onTyped('');
    navigate({ pathname, search: filters.site ? `site=${filters.site}` : '' });
  }

  return (
    <Screen title={t('admin.audit.title')} error={shown.error}>
      <VerifyChain />
      <h2>{t('admin.audit.events')}</h2>
      <AuditFilters
        key={`${toAddress(filters, admin.clock)} ${typed}`}
        filters={filters}
        typed={typed}
        onApply={apply}
        onClear={clear}
      />
      <div className="actions">
        <RefreshButton shown={shown} />
        <ExportButton
          key={shown.wanted}
          path="/admin/audit/export"
          name="audit"
          hint={t('admin.audit.exportHint')}
          body={body}
          problem={problem}
        />
      </div>
      <ListStatus shown={shown} empty={t('admin.audit.empty')} />
      {shown.list && <Events events={shown.list.rows} />}
      <MoreButton shown={shown} />
    </Screen>
  );
}

function Events({ events }) {
  const { t } = useLanguage();
  return (
    <RowTable
      rows={events}
      keyOf={(event) => event.seq}
      columns={[
        [t('admin.audit.what'), (event) => whatHappened(t, event)],
        [t('admin.audit.when'), (event) => <Time at={event.occurred_at} />],
        [t('admin.audit.who'), (event) => whoActed(t, event)],
        [t('admin.filters.site'), (event) => event.site_name],
        [t('admin.audit.about'), (event) => <About event={event} />],
        [t('admin.audit.details'), (event) => details(t, event.payload)],
        [t('admin.audit.number'), (event) => event.seq],
      ]}
    />
  );
}

function About({ event }) {
  const { t } = useLanguage();
  return (
    <>
      {named(t, 'admin.entity', event.entity_type)}
      {event.entity_id && <small>{event.entity_id}</small>}
      {event.entity_type === 'visit' && event.entity_id && (
        <OpenVisit id={event.entity_id} at={event.occurred_at} />
      )}
    </>
  );
}

/** Ids and codes, as the trail holds them. */
function details(t, payload) {
  const entries = Object.entries(payload);
  if (entries.length === 0) return null;
  return entries.map(([key, value]) => (
    <small key={key}>
      {named(t, 'admin.detail', key)}: {String(value)}
    </small>
  ));
}

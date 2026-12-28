import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import Filters from '../Filters.jsx';
import { exportProblem, listProblem, toAddress, toBody } from '../filters.js';
import ExportButton from './ExportButton.jsx';

/** The visitor register, the newest visit first: cards on a phone, a table on a wide screen. */
export default function Visits({ filters, register, typed, onTyped, openedId, onOpen }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const location = useLocation();
  const navigate = useNavigate();
  const { busy, load } = register;

  const body = toBody(filters, typed.search);
  const wanted = JSON.stringify(body);
  const problem = listProblem(filters);
  // A list or an error of other filters is not shown.
  const list = !problem && register.list?.wanted === wanted ? register.list : null;
  const failure = !problem && register.failure?.wanted === wanted ? register.failure : null;

  const missing = !problem && !list && !failure;
  useEffect(() => {
    if (!missing) return undefined;
    const timer = setTimeout(() => load(wanted), 0);
    return () => clearTimeout(timer);
  }, [missing, load, wanted]);

  // Back from a visit: the focus goes to its link instead of the title, and the browser scrolls
  // there. Only once, not each time the table is drawn again.
  const [returning] = useState(
    () => list?.visits.some((visit) => visit.visit_id === openedId) ?? false,
  );
  const opened = useRef(null);
  useEffect(() => {
    if (returning) opened.current?.focus();
  }, [returning]);

  const goTo = (changed) =>
    navigate({ pathname: location.pathname, search: toAddress(changed, clock) });

  function apply(changed, search, host) {
    if (JSON.stringify(toBody(changed, search)) === wanted) {
      // Nothing changed, so the admin wants to see what is new.
      if (!problem) load(wanted);
      return;
    }
    onTyped({ search, host });
    goTo(changed);
  }

  function clear() {
    onTyped({ search: '', host: null });
    navigate({
      pathname: location.pathname,
      search: filters.site ? `site=${filters.site}` : '',
    });
  }

  const empty = list?.visits.length === 0;
  return (
    <Screen title={t('admin.visits.title')} error={problem ?? failure?.code} focusTitle={!returning}>
      <Filters
        key={`${toAddress(filters, clock)} ${typed.search}`}
        filters={filters}
        typed={typed}
        onApply={apply}
        onClear={clear}
      />
      <div className="actions">
        <button type="button" disabled={busy || !!problem} onClick={() => load(wanted)}>
          {failure && !failure.more ? t('common.retry') : t('onSite.refresh')}
        </button>
        <ExportButton key={wanted} body={body} problem={exportProblem(filters)} />
      </div>
      <p role="status">
        {busy && t('common.wait')}
        {!busy && list && t('onSite.updated', { time: clock.formatClock(list.updatedAt) })}
        {!busy && empty && ` ${t('admin.visits.empty')}`}
      </p>
      {list && !empty && (
        <Table
          visits={list.visits}
          search={location.search}
          openedId={openedId}
          openedRef={opened}
          onOpen={onOpen}
        />
      )}
      {list?.nextCursor && (
        <button type="button" disabled={busy} onClick={() => load(wanted, list)}>
          {failure?.more ? t('common.retry') : t('onSite.more')}
        </button>
      )}
    </Screen>
  );
}

const COLUMNS = [
  'visitor',
  'mobile',
  'type',
  'gate',
  'host',
  'approval',
  'status',
  'checkIn',
  'checkOut',
];

function Table({ visits, search, openedId, openedRef, onOpen }) {
  const { t } = useLanguage();
  return (
    <table className="register">
      <thead>
        <tr>
          {COLUMNS.map((column) => (
            <th key={column} scope="col">
              {t(`admin.visits.${column}`)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {visits.map((visit) => (
          <Line
            key={visit.visit_id}
            visit={visit}
            to={{ pathname: `/admin/visits/${visit.visit_id}`, search }}
            linkRef={visit.visit_id === openedId ? openedRef : undefined}
            onOpen={() => onOpen(visit.visit_id)}
          />
        ))}
      </tbody>
    </table>
  );
}

function Line({ visit, to, linkRef, onOpen }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  // On a card there is no heading row, so each value carries its label.
  const cell = (column, value) => <td data-label={t(`admin.visits.${column}`)}>{value}</td>;
  const time = (iso) => iso && <time dateTime={iso}>{clock.formatTime(iso)}</time>;

  return (
    <tr>
      <th scope="row">
        <Link ref={linkRef} to={to} onClick={onOpen}>
          {visit.visitor_name}
        </Link>
        {visit.visitor_company && <small>{visit.visitor_company}</small>}
      </th>
      {cell('mobile', t('admin.visits.last4', { digits: visit.mobile_last4 }))}
      {cell('type', t(`details.type.${visit.visitor_type}`))}
      {cell('gate', `${visit.site_name}, ${visit.gate_name}`)}
      {cell('host', visit.host_name)}
      {cell('approval', visit.host_name && t(`admin.approval.${visit.approval_state}`))}
      {cell(
        'status',
        <>
          <span className={`status ${visit.status}`}>{t(`admin.status.${visit.status}`)}</span>
          {visit.overridden && <small>{t('admin.visits.overridden')}</small>}
        </>,
      )}
      {cell('checkIn', time(visit.check_in_at))}
      {cell('checkOut', time(visit.check_out_at))}
    </tr>
  );
}

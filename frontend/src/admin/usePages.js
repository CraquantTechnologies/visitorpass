import { useCallback, useEffect, useRef, useState } from 'react';

import { adminSession } from '../api/adminSession.js';
import { errorCode } from '../api/client.js';

const PAGE_SIZE = 50;

// How each list gets a page: (filters, cursor) => { rows, nextCursor, counts }

/** With the filters in the body, because the search text must not be in an address. */
const posted = (path, name) => async (body, cursor) => {
  const reply = await adminSession.sendSignedIn(path, {
    method: 'POST',
    body: { ...body, limit: PAGE_SIZE, cursor },
  });
  return { rows: reply[name], nextCursor: reply.next_cursor };
};

/** With the filters in the address: only where they are ids, codes and days. */
const fetched = (path, name = 'rows') => async (filters, cursor) => {
  const query = new URLSearchParams({ ...filters, limit: PAGE_SIZE, ...(cursor && { cursor }) });
  const reply = await adminSession.sendSignedIn(`${path}?${query}`);
  return { rows: reply[name], nextCursor: reply.next_cursor, counts: reply.counts };
};

export const VISITS = posted('/admin/visits/search', 'visits');
export const HOSTS = posted('/admin/hosts/search', 'hosts');
export const GUARDS = posted('/admin/users/search', 'guards');
export const DEVICES = fetched('/admin/devices', 'items');
export const EVENTS = posted('/admin/audit/search', 'events');
export const APPROVALS_REPORT = fetched('/admin/reports/approvals');
export const OVERRIDES_REPORT = fetched('/admin/reports/overrides');

/**
 * The rows of a list. It is kept in Frame.jsx, so coming back from a visit finds the same list. It
 * never refreshes by itself: every request counts as use, and would keep an unattended session
 * open.
 *
 * wanted is the filters as text. It tells which filters a list or an error belongs to, and stays
 * in memory only, because it can hold a name or a mobile.
 */
export function usePages(getPage) {
  const [list, setList] = useState(null); // { wanted, rows, counts, nextCursor, updatedAt }
  const [failure, setFailure] = useState(null); // { wanted, code, more }
  const [busy, setBusy] = useState(false);
  const newest = useRef(0); // only the newest request may change the list

  /** The first page, or the next one of before. */
  const load = useCallback(
    async (wanted, before = null) => {
      newest.current += 1;
      const mine = newest.current;
      setBusy(true);
      let change;
      try {
        const page = await getPage(JSON.parse(wanted), before?.nextCursor);
        const next = {
          wanted,
          rows: [...(before?.rows ?? []), ...page.rows],
          counts: before?.counts ?? page.counts,
          nextCursor: page.nextCursor,
          updatedAt: before?.updatedAt ?? new Date().toISOString(),
        };
        change = () => {
          setList(next);
          setFailure(null);
        };
      } catch (caught) {
        // The old list stays.
        change = () => setFailure({ wanted, code: errorCode(caught), more: before !== null });
      }
      if (mine !== newest.current) return;
      change();
      setBusy(false);
    },
    [getPage],
  );

  /** After a change to the data. The next visit to the list asks again. */
  const forget = useCallback(() => {
    newest.current += 1; // also what is still on its way
    setList(null);
    setFailure(null);
    setBusy(false);
  }, []);

  return { list, failure, busy, load, forget };
}

/**
 * What a screen shows of its pages for these filters, and loads if there is nothing yet. problem
 * is why the filters cannot be asked for, or null.
 */
export function useFiltered(pages, body, problem) {
  const { busy, load } = pages;
  const wanted = JSON.stringify(body);
  // A list or an error of other filters is not shown.
  const list = !problem && pages.list?.wanted === wanted ? pages.list : null;
  const failure = !problem && pages.failure?.wanted === wanted ? pages.failure : null;

  const missing = !problem && !list && !failure;
  useEffect(() => {
    if (!missing) return undefined;
    const timer = setTimeout(() => load(wanted), 0);
    return () => clearTimeout(timer);
  }, [missing, load, wanted]);

  return {
    wanted,
    list,
    failure,
    busy,
    error: problem ?? failure?.code,
    canLoad: !busy && !problem,
    isSame: (other) => JSON.stringify(other) === wanted,
    refresh: () => {
      if (!problem) load(wanted);
    },
    more: () => load(wanted, list),
  };
}

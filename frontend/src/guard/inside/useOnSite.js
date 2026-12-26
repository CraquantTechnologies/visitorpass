import { useCallback, useEffect, useRef, useState } from 'react';

import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';

const PAGE_SIZE = 100;
const REFRESH_MS = 30_000;

function getPage(cursor) {
  const query = new URLSearchParams({ limit: PAGE_SIZE });
  if (cursor) query.set('cursor', cursor); // a time and a visit ID, nothing personal
  return sendSignedIn(`/visits/on-site?${query}`);
}

/**
 * Who is inside, the newest first. It refreshes 30 seconds after the last reply, but not while
 * paused or while the phone's screen is off, and stops when the screen closes.
 */
export function useOnSite(paused) {
  const [list, setList] = useState(null); // { visits, total, nextCursor, pages, updatedAt }
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(true);
  const [replies, setReplies] = useState(0); // counted, so that every reply starts the timer again
  const [hidden, setHidden] = useState(document.hidden);
  // Only the newest request may change the list, so an old reply cannot bring back a closed visit.
  const newest = useRef(0);

  /** Run a request that returns the new list. It changes no state before the reply. */
  const load = useCallback(async (request) => {
    newest.current += 1;
    const mine = newest.current;
    const isNewest = () => mine === newest.current;
    try {
      const loaded = await request(isNewest);
      if (!isNewest()) return;
      setList({ ...loaded, updatedAt: new Date().toISOString() });
      setError(null);
    } catch (caught) {
      if (!isNewest()) return;
      setError(errorCode(caught)); // the old list stays
    }
    setBusy(false);
    setReplies((count) => count + 1);
  }, []);

  /** As many pages as are open, swapped in together. */
  const reload = useCallback(
    (pages) =>
      load(async (isNewest) => {
        const visits = [];
        let reply = { next_cursor: null };
        let loaded = 0;
        do {
          reply = await getPage(reply.next_cursor);
          visits.push(...reply.visits);
          loaded += 1;
        } while (reply.next_cursor && loaded < pages && isNewest());
        return { visits, total: reply.total, nextCursor: reply.next_cursor, pages: loaded };
      }),
    [load],
  );

  const pages = list?.pages ?? 1;
  const refresh = useCallback(() => {
    setBusy(true);
    reload(pages);
  }, [reload, pages]);

  function loadMore() {
    setBusy(true);
    load(async () => {
      const reply = await getPage(list.nextCursor);
      const known = new Set(list.visits.map((visit) => visit.visit_id));
      const more = reply.visits.filter((visit) => !known.has(visit.visit_id));
      return {
        visits: [...list.visits, ...more],
        total: reply.total,
        nextCursor: reply.next_cursor,
        pages: list.pages + 1,
      };
    });
  }

  /** Take a closed visit off the list at once. */
  function remove(visitId) {
    setList(
      (current) =>
        current && {
          ...current,
          visits: current.visits.filter((visit) => visit.visit_id !== visitId),
          total: current.total - 1,
        },
    );
  }

  useEffect(() => {
    reload(1);
    return () => {
      newest.current += 1; // the screen closed: ignore what is still on its way
    };
  }, [reload]);

  useEffect(() => {
    const onChange = () => {
      setHidden(document.hidden);
      if (!document.hidden && !paused) refresh();
    };
    document.addEventListener('visibilitychange', onChange);
    return () => document.removeEventListener('visibilitychange', onChange);
  }, [paused, refresh]);

  useEffect(() => {
    if (busy || paused || hidden) return undefined;
    const timer = setTimeout(refresh, REFRESH_MS);
    return () => clearTimeout(timer);
  }, [busy, replies, paused, hidden, refresh]);

  return { list, error, busy, refresh, loadMore, remove };
}

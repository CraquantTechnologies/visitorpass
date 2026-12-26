import { useCallback, useEffect, useRef, useState } from 'react';

import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';

const PAGE_SIZE = 100;
const REFRESH_MS = 30_000;

function getPage(state, cursor) {
  const query = new URLSearchParams({ state, limit: PAGE_SIZE });
  if (cursor) query.set('cursor', cursor); // a time and an ID, nothing personal
  return sendSignedIn(`/visits/approvals?${query}`);
}

/**
 * The requests in one state, the newest first. Refreshes like useOnSite: 30 seconds after the last
 * reply, but not while paused or while the phone's screen is off.
 */
export function useApprovals(state, paused) {
  // The last reply and the state it was for: { state, list, error }
  const [result, setResult] = useState(null);
  const [refreshing, setRefreshing] = useState(false);
  const [replies, setReplies] = useState(0); // counted, so that every reply starts the timer again
  const [hidden, setHidden] = useState(document.hidden);
  const newest = useRef(0); // only the newest request may change the list

  const current = result?.state === state ? result : null;
  const list = current?.list ?? null; // { approvals, nextCursor, pages, updatedAt }
  const busy = refreshing || current === null;

  /** Run a request that returns the new list. It changes no state before the reply. */
  const load = useCallback(
    async (request) => {
      newest.current += 1;
      const mine = newest.current;
      const isNewest = () => mine === newest.current;
      try {
        const loaded = await request(isNewest);
        if (!isNewest()) return;
        const updatedAt = new Date().toISOString();
        setResult({ state, list: { ...loaded, updatedAt }, error: null });
      } catch (caught) {
        if (!isNewest()) return;
        const error = errorCode(caught);
        // The old list stays, unless it was for another state.
        setResult((old) => ({ state, list: old?.state === state ? old.list : null, error }));
      }
      setRefreshing(false);
      setReplies((count) => count + 1);
    },
    [state],
  );

  /** As many pages as are open, swapped in together. */
  const reload = useCallback(
    (pages) =>
      load(async (isNewest) => {
        const approvals = [];
        let reply = { next_cursor: null };
        let loaded = 0;
        do {
          reply = await getPage(state, reply.next_cursor);
          approvals.push(...reply.approvals);
          loaded += 1;
        } while (reply.next_cursor && loaded < pages && isNewest());
        return { approvals, nextCursor: reply.next_cursor, pages: loaded };
      }),
    [load, state],
  );

  const pages = list?.pages ?? 1;
  const refresh = useCallback(() => {
    setRefreshing(true);
    reload(pages);
  }, [reload, pages]);

  function loadMore() {
    setRefreshing(true);
    load(async () => {
      const reply = await getPage(state, list.nextCursor);
      const known = new Set(list.approvals.map((line) => line.visit_id));
      const more = reply.approvals.filter((line) => !known.has(line.visit_id));
      return {
        approvals: [...list.approvals, ...more],
        nextCursor: reply.next_cursor,
        pages: list.pages + 1,
      };
    });
  }

  useEffect(() => {
    reload(1);
    return () => {
      newest.current += 1; // another state, or the screen closed: ignore what is on its way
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

  return { list, error: current?.error ?? null, busy, refresh, loadMore };
}

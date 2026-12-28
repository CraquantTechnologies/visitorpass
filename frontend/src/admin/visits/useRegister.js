import { useCallback, useRef, useState } from 'react';

import { adminSession } from '../../api/adminSession.js';
import { errorCode } from '../../api/client.js';

const PAGE_SIZE = 50;

/**
 * The visits on the screen. It is kept in Frame.jsx, so coming back from a visit finds the same
 * list. It never refreshes by itself: every request counts as use, and would keep an unattended
 * session open.
 *
 * wanted is the request's body as text. It tells which filters a list or an error belongs to, and
 * stays in memory only, because it can hold a name or a mobile.
 */
export function useRegister() {
  const [list, setList] = useState(null); // { wanted, visits, nextCursor, updatedAt }
  const [failure, setFailure] = useState(null); // { wanted, code, more }
  const [busy, setBusy] = useState(false);
  const newest = useRef(0); // only the newest request may change the list

  /** The first page, or the next one of before. */
  const load = useCallback(async (wanted, before = null) => {
    newest.current += 1;
    const mine = newest.current;
    setBusy(true);
    let change;
    try {
      const body = { ...JSON.parse(wanted), limit: PAGE_SIZE };
      if (before) body.cursor = before.nextCursor;
      const reply = await adminSession.sendSignedIn('/admin/visits/search', {
        method: 'POST',
        body,
      });
      const visits = [...(before?.visits ?? []), ...reply.visits];
      const updatedAt = before?.updatedAt ?? new Date().toISOString();
      change = () => {
        setList({ wanted, visits, nextCursor: reply.next_cursor, updatedAt });
        setFailure(null);
      };
    } catch (caught) {
      // The old list stays.
      change = () => setFailure({ wanted, code: errorCode(caught), more: before !== null });
    }
    if (mine !== newest.current) return;
    change();
    setBusy(false);
  }, []);

  return { list, failure, busy, load };
}

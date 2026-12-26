import { useCallback, useEffect, useRef, useState } from 'react';

import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';
import { useAction } from '../useAction.js';

const REFRESH_MS = 5_000;
// Asking again cannot help: the visit is closed, was never sent to a host, or the host is gone.
const NO_MORE_LINKS = new Set(['visit_not_open', 'approval_not_requested', 'host_unavailable']);

/**
 * What the host said about one visit (docs/decisions/0012). While the host has not answered, it
 * refreshes 5 seconds after the last reply, but not while the phone's screen is off. Without a
 * visit ID it does nothing.
 */
export function useApproval(visitId) {
  const [approval, setApproval] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [replies, setReplies] = useState(0); // counted, so that every reply starts the timer again
  const [hidden, setHidden] = useState(document.hidden);
  const [resent, setResent] = useState(false);
  const { busy: sending, error: sendError, setError: setSendError, run } = useAction();
  const newest = useRef(0); // only the newest request may change what is shown
  const closed = useRef(false);
  const resendKey = useRef(null); // the Idempotency-Key of a press that has no clear answer yet

  const load = useCallback(async () => {
    newest.current += 1;
    const mine = newest.current;
    try {
      const found = await sendSignedIn(`/visits/${visitId}/approval`);
      if (mine !== newest.current) return;
      setApproval(found);
      setLoadError(null);
    } catch (caught) {
      if (mine !== newest.current) return;
      setLoadError(errorCode(caught)); // the last known state stays
    }
    setLoading(false);
    setReplies((count) => count + 1);
  }, [visitId]);

  const refresh = useCallback(() => {
    if (closed.current) return;
    setLoading(true);
    load();
  }, [load]);

  useEffect(() => {
    if (visitId === null) return undefined;
    closed.current = false;
    const first = setTimeout(load, 0);
    return () => {
      clearTimeout(first);
      closed.current = true;
      newest.current += 1; // the screen closed: ignore what is still on its way
    };
  }, [visitId, load]);

  const waiting =
    visitId !== null &&
    loadError !== 'visit_not_found' &&
    (approval === null || approval.state === 'pending');

  useEffect(() => {
    const onChange = () => {
      setHidden(document.hidden);
      if (!document.hidden && waiting) refresh();
    };
    document.addEventListener('visibilitychange', onChange);
    return () => document.removeEventListener('visibilitychange', onChange);
  }, [waiting, refresh]);

  useEffect(() => {
    if (!waiting || loading || hidden) return undefined;
    const timer = setTimeout(refresh, REFRESH_MS);
    return () => clearTimeout(timer);
  }, [waiting, loading, replies, hidden, refresh]);

  /** Send the host a new link. Also after the request expired: it is then open again. */
  function resend() {
    resendKey.current ??= crypto.randomUUID();
    setResent(false);
    run(
      async () => {
        await sendSignedIn(`/visits/${visitId}/resend-link`, {
          method: 'POST',
          headers: { 'Idempotency-Key': resendKey.current },
        });
        resendKey.current = null;
        setResent(true);
        refresh();
      },
      (failure, caught) => {
        // A refusal is a clear answer. After a lost reply or a server fault, the link may have
        // been sent, so the next press must repeat the same request.
        if (caught.status >= 400 && caught.status < 500) resendKey.current = null;
        refresh();
        // The general text says to pick another host, which is not possible any more.
        if (failure !== 'host_not_found') return false;
        setSendError('host_unavailable');
        return true;
      },
    );
  }

  return {
    approval,
    error: sendError ?? loadError,
    sending,
    resent,
    resend,
    canResend:
      (approval?.state === 'pending' || approval?.state === 'expired') &&
      !NO_MORE_LINKS.has(sendError),
  };
}

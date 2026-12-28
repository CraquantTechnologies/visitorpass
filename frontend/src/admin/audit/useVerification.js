import { useEffect, useRef, useState } from 'react';

import { adminSession } from '../../api/adminSession.js';
import { errorCode } from '../../api/client.js';

const EXPIRED = 'audit_position_invalid';
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * One run through the audit chain, step by step. After each step it waits as long as that step
 * took: the check slows down the gate's requests, and they need room in between.
 *
 * Only start() and goOn() begin sending, and it ends by itself at the end of the chain, with
 * stop(), or when the screen is left.
 */
export function useVerification() {
  // idle, running or stopping. reply is the last step's, and says where to go on.
  const [state, setState] = useState({ phase: 'idle', reply: null, error: null });
  const stopped = useRef(false);
  const gone = useRef(false);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
    };
  }, []);

  async function run(from) {
    stopped.current = false;
    setState({ phase: 'running', reply: from, error: null });
    let reply = from;
    do {
      const began = performance.now();
      try {
        reply = await adminSession.sendSignedIn('/admin/audit/verify', {
          method: 'POST',
          body: { position: reply?.position ?? null },
        });
      } catch (caught) {
        const error = errorCode(caught);
        // A position that is too old is of no more use; after any other fault the run can go on.
        if (error === EXPIRED) reply = null;
        if (!gone.current) setState({ phase: 'idle', reply, error });
        return;
      }
      if (gone.current) return;
      const latest = reply;
      setState((current) => ({ ...current, reply: latest }));
      if (!reply.done && !stopped.current) await pause(performance.now() - began);
      if (gone.current) return;
    } while (!reply.done && !stopped.current);
    setState({ phase: 'idle', reply, error: null });
  }

  return {
    ...state,
    start: () => run(null),
    goOn: () => run(state.reply),
    stop: () => {
      stopped.current = true;
      setState((current) => ({ ...current, phase: 'stopping' }));
    },
  };
}

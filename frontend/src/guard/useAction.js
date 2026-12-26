import { useState } from 'react';

import { errorCode } from '../api/client.js';

/** Runs one request at a time for a screen and keeps its error code for display. */
export function useAction(initialError = null) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(initialError);

  /** onError may handle the code itself; return true to show nothing here. */
  async function run(action, onError) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      const code = errorCode(caught);
      if (!onError?.(code, caught)) setError(code);
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, setError, run };
}

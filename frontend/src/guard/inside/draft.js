// The list of who is inside. Kept in memory only, never in browser storage or a URL.
export function newInsideList() {
  return {
    kind: 'inside', // which of the guard's tasks this is, see GuardArea
    key: crypto.randomUUID(),
    force: null, // the force-out being filled in
    notice: null, // error code from the last force-out
    forcedOut: null, // the name of the visitor just forced out
  };
}

/** key is the Idempotency-Key, the same for every try until the guard leaves the screen. */
export const newForceOut = (visit) => ({ visit, key: crypto.randomUUID(), reason: '', note: '' });

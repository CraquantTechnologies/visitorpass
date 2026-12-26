// The requests to hosts. Kept in memory only, never in browser storage or a URL.
export function newWaitingList() {
  return {
    kind: 'waiting', // which of the guard's tasks this is, see GuardArea
    key: crypto.randomUUID(),
    state: 'pending', // the state shown; the server lists one at a time
    open: null, // the request opened from the list
  };
}

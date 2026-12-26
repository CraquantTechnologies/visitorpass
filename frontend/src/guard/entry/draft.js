// The visitor being entered. Kept in memory only, never in browser storage or a URL.

/** No OTP asked for yet. limited: the server said no more may be sent. */
export const NO_SENDS = { sends: 0, firstSentAt: null, limited: false };

export function newEntry() {
  return {
    kind: 'entry', // which of the guard's tasks this is, see GuardArea
    // Also the Idempotency-Key. It stays the same for every submit of this entry, even after an
    // edit: if a lost reply had in fact succeeded, the server refuses instead of saving twice.
    key: crypto.randomUUID(),
    step: 'mobile', // mobile, otp, pick, photo, details, host, inside, pass
    notice: null, // error code to show when the step opens
    returnTo: null, // where the OTP step goes next, if it was reached from a later step
    mobile: '',
    otpSends: NO_SENDS,
    otpToken: null,
    visitors: [],
    visitorId: null,
    consent: false,
    photo: null, // the re-encoded JPEG
    photoToken: null,
    form: { name: '', company: '', type: '', purpose: '', idType: '', idLast4: '' },
    host: null, // whom to ask for approval: { id, name, department }; optional
    inside: null, // the open visit that stopped this entry: { visit_id, since, gate_name }
    visit: null, // the server's reply
  };
}

/**
 * The entry after a visit that stopped it was closed: that person can be checked in now.
 * Without a visit ID, nobody on this mobile is inside any more.
 */
export function release(entry, visitId = null) {
  const closed = (inside) => visitId === null || inside.visit_id === visitId;
  return {
    ...entry,
    step: entry.step === 'inside' ? 'details' : entry.step,
    notice: null,
    inside: null,
    visitors: entry.visitors.map((visitor) =>
      visitor.inside && closed(visitor.inside) ? { ...visitor, inside: null } : visitor,
    ),
  };
}

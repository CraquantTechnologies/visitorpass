// The visitor being entered. Kept in memory only, never in browser storage or a URL.

/** No OTP asked for yet. limited: the server said no more may be sent. */
export const NO_SENDS = { sends: 0, firstSentAt: null, limited: false };

export function newEntry() {
  return {
    // Also the Idempotency-Key. It stays the same for every submit of this entry, even after an
    // edit: if a lost reply had in fact succeeded, the server refuses instead of saving twice.
    key: crypto.randomUUID(),
    step: 'mobile', // mobile, otp, pick, photo, details, pass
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
    visit: null, // the server's reply
  };
}

// The check-out in progress. Kept in memory only, never in browser storage or a URL.
import { NO_SENDS } from '../entry/draft.js';

/** resume: the entry that found its visitor already inside. It waits here until they are out. */
export function newCheckOut({ mobile = '', resume = null } = {}) {
  return {
    kind: 'checkOut', // which of the guard's tasks this is, see GuardArea
    key: crypto.randomUUID(),
    step: 'mobile', // mobile, otp, pick, confirm, photo, unsure, done
    notice: null, // error code to show when the step opens
    resume,
    mobile,
    otpSends: NO_SENDS,
    otpToken: null,
    otpOverridden: false, // then the server wants a new photo
    visits: [], // the cards, the newest first
    foundAt: 0, // when they were looked up, to say how long someone has been inside
    visit: null, // the chosen card
    keys: {}, // visit ID -> its Idempotency-Key, the same for every try of this check-out
    entryPhotos: {}, // visit ID -> { file, error }; both null while it loads
    photo: null, // the new photo after an override
    photoToken: null,
    closed: null, // the server's reply
  };
}

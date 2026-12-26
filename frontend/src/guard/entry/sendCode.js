import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';

export const post = (path, body) => sendSignedIn(path, { method: 'POST', body });

/**
 * Send a visitor a code. Returns the new count and the error code, if any. The check-out passes
 * its own send, which adds the purpose.
 */
export async function sendCode(mobile, before, send = post) {
  let error = null;
  try {
    await send('/otp/send', { mobile });
  } catch (caught) {
    error = errorCode(caught);
  }
  // The server also counts a send that the SMS provider then refused.
  const counted = error === null || error === 'visitor_sms_unavailable';
  return {
    error,
    otpSends: {
      sends: before.sends + (counted ? 1 : 0),
      firstSentAt: before.firstSentAt ?? Date.now(),
      limited: before.limited || error === 'visitor_otp_rate_limited',
    },
  };
}

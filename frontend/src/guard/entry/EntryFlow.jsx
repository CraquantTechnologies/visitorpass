import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';
import Details from './Details.jsx';
import { newEntry, NO_SENDS } from './draft.js';
import Mobile from './Mobile.jsx';
import Pass from './Pass.jsx';
import Photo from './Photo.jsx';
import PickVisitor from './PickVisitor.jsx';
import VisitorOtp from './VisitorOtp.jsx';

const post = (path, body) => sendSignedIn(path, { method: 'POST', body });

/**
 * Registers one visitor, step by step (docs/decisions/0010). The server decides whether an OTP is
 * needed: the lookup answers 403 otp_required, and only then does the OTP step appear.
 */
export default function EntryFlow({ entry, setEntry, gateName, onNoShift }) {
  // A late reply must not touch another visitor's entry.
  const update = (patch) =>
    setEntry((current) => (current?.key === entry.key ? { ...current, ...patch } : current));
  const go = (step, patch) => update({ notice: null, ...patch, step });

  /** Ask who is stored for the mobile, then go on. */
  async function lookUp(mobile, otpToken, patch = {}) {
    const { visitors } = await post('/visitors/lookup', { mobile, otp_token: otpToken });
    const returnTo = 'returnTo' in patch ? patch.returnTo : entry.returnTo;
    go(returnTo ?? (visitors.length > 0 ? 'pick' : 'photo'), {
      ...patch,
      visitors,
      returnTo: null,
      otpSends: NO_SENDS,
    });
  }

  /** Send a code. Returns the new count and the error code, if any. */
  async function sendCode(mobile, before) {
    let error = null;
    try {
      await post('/otp/send', { mobile });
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

  const cancel = () => setEntry(null);
  const next = () => setEntry(newEntry());
  const common = { entry, update, go, cancel };

  switch (entry.step) {
    case 'otp':
      return <VisitorOtp {...common} post={post} lookUp={lookUp} sendCode={sendCode} />;
    case 'pick':
      return <PickVisitor {...common} />;
    case 'photo':
      return <Photo {...common} />;
    case 'details':
      return <Details {...common} onNoShift={onNoShift} onNewEntry={next} />;
    case 'pass':
      return <Pass entry={entry} gateName={gateName} onNext={next} onHome={cancel} />;
    default:
      return <Mobile {...common} lookUp={lookUp} sendCode={sendCode} />;
  }
}

import AlreadyInside from './AlreadyInside.jsx';
import Details from './Details.jsx';
import { newEntry, NO_SENDS } from './draft.js';
import Mobile from './Mobile.jsx';
import Pass from './Pass.jsx';
import Photo from './Photo.jsx';
import PickHost from './PickHost.jsx';
import PickVisitor from './PickVisitor.jsx';
import { post } from './sendCode.js';
import VisitorOtp from './VisitorOtp.jsx';

/**
 * Registers one visitor, step by step (docs/decisions/0010). The server decides whether an OTP is
 * needed: the lookup answers 403 otp_required, and only then does the OTP step appear.
 */
export default function EntryFlow({ entry, setEntry, gateName, onNoShift, onCheckOut }) {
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

  const cancel = () => setEntry(null);
  const next = () => setEntry(newEntry());
  const common = { entry, update, go, cancel };

  switch (entry.step) {
    case 'otp':
      return <VisitorOtp {...common} post={post} lookUp={lookUp} />;
    case 'pick':
      return <PickVisitor {...common} onCheckOut={onCheckOut} />;
    case 'photo':
      return <Photo {...common} />;
    case 'details':
      return <Details {...common} onNoShift={onNoShift} onNewEntry={next} />;
    case 'host':
      return <PickHost {...common} />;
    case 'inside':
      return <AlreadyInside {...common} onCheckOut={onCheckOut} />;
    case 'pass':
      return <Pass entry={entry} gateName={gateName} onNext={next} onHome={cancel} />;
    default:
      return <Mobile {...common} lookUp={lookUp} />;
  }
}

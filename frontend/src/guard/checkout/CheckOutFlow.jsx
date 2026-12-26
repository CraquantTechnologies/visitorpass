import { errorCode } from '../../api/client.js';
import { sendSignedIn } from '../../api/session.js';
import { useLanguage } from '../../i18n/context.js';
import { NO_SENDS, release } from '../entry/draft.js';
import { post } from '../entry/sendCode.js';
import VisitorOtp from '../entry/VisitorOtp.jsx';
import CheckedOut from './CheckedOut.jsx';
import CheckOutMobile from './CheckOutMobile.jsx';
import Confirm from './Confirm.jsx';
import { newCheckOut } from './draft.js';
import ExitPhoto from './ExitPhoto.jsx';
import PickCard from './PickCard.jsx';
import Unsure from './Unsure.jsx';

const PHOTO_TIMEOUT_MS = 45_000;
const OTP_AGAIN = new Set(['otp_required', 'otp_token_invalid']);
const CLOSED = new Set(['visit_not_open', 'visit_not_found']);
// The body changed after a try that did succeed, so its reply was lost.
const KEY_SPENT = new Set(['idempotency_key_reused', 'idempotency_key_expired']);
const NO_MATCH = new Set(['no_open_visit', 'country_code_needed']);

const postToLeave = (path, body) => post(path, { ...body, purpose: 'check_out' });

/** Checks one visitor out by their mobile, step by step (docs/decisions/0011). */
export default function CheckOutFlow({ draft, setTask, gateName, onNoShift, onInside }) {
  const { t } = useLanguage();

  // A late reply must not touch another task.
  const change = (makePatch) =>
    setTask((current) =>
      current?.key === draft.key ? { ...current, ...makePatch(current) } : current,
    );
  const update = (patch) => change(() => patch);
  const go = (step, patch) => update({ notice: null, ...patch, step });

  /**
   * Load the entry photo, once for each visit: the server records every view. This runs from a
   * tap and not from an effect, which React runs twice in development.
   */
  async function loadPhoto(visitId) {
    const set = (photo) =>
      change(({ entryPhotos }) => ({ entryPhotos: { ...entryPhotos, [visitId]: photo } }));
    set({ file: null, error: null });
    try {
      const options = { reply: 'file', timeoutMs: PHOTO_TIMEOUT_MS };
      set({ file: await sendSignedIn(`/visits/${visitId}/photo`, options), error: null });
    } catch (caught) {
      set({ file: null, error: errorCode(caught) });
    }
  }

  function choose(visit, patch) {
    const id = visit.visit_id;
    const keys = { ...draft.keys, [id]: draft.keys[id] ?? crypto.randomUUID() };
    // Another person's new photo must not go with this one.
    const other = draft.visit !== null && draft.visit.visit_id !== id;
    const fresh = other ? { photo: null, photoToken: null } : {};
    go('confirm', { ...fresh, ...patch, visit, keys });
    if (!draft.entryPhotos[id]) loadPhoto(id);
  }

  /** Ask who is inside with this mobile, then show the card or the choice. */
  async function lookUp(mobile, otpToken, patch = {}) {
    const { visits } = await post('/checkout/lookup', { mobile, otp_token: otpToken });
    const found = { ...patch, visits, foundAt: Date.now(), otpSends: NO_SENDS };
    // Back from a new OTP: the same card, if that person is still inside.
    const before = visits.find((visit) => visit.visit_id === draft.visit?.visit_id);
    const only = visits.length === 1 ? visits[0] : null;
    if (before ?? only) choose(before ?? only, found);
    else go('pick', { ...found, visit: null });
  }

  /** The lookup found nobody, or too many. */
  function onNoMatch(failure) {
    if (!NO_MATCH.has(failure)) return false;
    go('mobile', { notice: failure });
    return true;
  }

  async function checkOut(photoToken) {
    const id = draft.visit.visit_id;
    const closed = await sendSignedIn(`/visits/${id}/check-out`, {
      method: 'POST',
      body: { mobile: draft.mobile, otp_token: draft.otpToken, photo_token: photoToken },
      headers: { 'Idempotency-Key': draft.keys[id] },
    });
    go('done', { closed, resume: draft.resume && release(draft.resume, id) });
  }

  function onCheckOutFailure(failure) {
    const { step, resume, visit } = draft;
    if (failure === 'no_open_shift') onNoShift(failure);
    else if (OTP_AGAIN.has(failure)) {
      const again = { otpToken: null, otpOverridden: false, otpSends: NO_SENDS };
      go('otp', { ...again, notice: failure });
    } else if (step === 'confirm' && ['photo_required', 'photo_invalid'].includes(failure)) {
      go('photo', { photo: null, photoToken: null, notice: failure });
    } else if (CLOSED.has(failure)) {
      const waiting = resume && release(resume, visit.visit_id);
      go('mobile', { visit: null, visits: [], resume: waiting, notice: failure });
    } else if (KEY_SPENT.has(failure)) {
      go('unsure', { resume: resume && release(resume, visit.visit_id) });
    } else return false;
    return true;
  }

  const home = () => setTask(null);
  const resume = draft.resume && (() => setTask(draft.resume));
  const common = { draft, update, go, cancel: home };

  switch (draft.step) {
    case 'otp':
      return (
        <VisitorOtp
          entry={draft}
          update={update}
          go={go}
          cancel={home}
          cancelLabel={t('common.cancel')}
          post={postToLeave}
          lookUp={lookUp}
          onFailure={onNoMatch}
        />
      );
    case 'pick':
      return <PickCard {...common} onPick={choose} />;
    case 'confirm':
      return (
        <Confirm
          {...common}
          onLoadPhoto={() => loadPhoto(draft.visit.visit_id)}
          onCheckOut={() => checkOut(draft.photoToken)}
          onFailure={onCheckOutFailure}
        />
      );
    case 'photo':
      return <ExitPhoto {...common} onCheckOut={checkOut} onFailure={onCheckOutFailure} />;
    case 'unsure':
      return <Unsure onResume={resume} onInside={onInside} onHome={home} />;
    case 'done':
      return (
        <CheckedOut
          draft={draft}
          gateName={gateName}
          onResume={resume}
          onNext={() => setTask(newCheckOut())}
          onHome={home}
        />
      );
    default:
      return (
        <CheckOutMobile
          draft={draft}
          update={update}
          go={go}
          onBack={resume ?? home}
          lookUp={lookUp}
          post={postToLeave}
          isNoMatch={(failure) => NO_MATCH.has(failure)}
        />
      );
  }
}

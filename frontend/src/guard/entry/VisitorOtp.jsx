import { useEffect, useState } from 'react';

import { errorCode } from '../../api/client.js';
import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import { NO_SENDS } from './draft.js';
import Override from './Override.jsx';
import { sendCode } from './sendCode.js';
import StepButtons from './StepButtons.jsx';

const OTP_LENGTH = 6;
// When the server allows the override (docs/decisions/0009). It has the last word; this only
// decides when the button is worth showing.
const OVERRIDE_AFTER_SENDS = 2;
const OVERRIDE_AFTER_MS = 60_000;

const waitLeft = (sentAt) => (sentAt === null ? null : sentAt + OVERRIDE_AFTER_MS - Date.now());

/**
 * The visitor's OTP, for an entry or a check-out. The token it earns is kept in the draft and
 * never shown. onFailure(code) may take the guard elsewhere; it then returns true.
 */
export default function VisitorOtp({
  entry,
  update,
  go,
  cancel,
  cancelLabel,
  post,
  lookUp,
  onFailure = () => false,
}) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction(entry.notice);
  const [code, setCode] = useState('');
  const [sentAgain, setSentAgain] = useState(false);
  const [overriding, setOverriding] = useState(false);
  const { sends, firstSentAt, limited } = entry.otpSends;
  const [waited, setWaited] = useState(() => firstSentAt !== null && waitLeft(firstSentAt) <= 0);

  useEffect(() => {
    if (firstSentAt === null) return undefined;
    const timer = setTimeout(() => setWaited(true), Math.max(0, waitLeft(firstSentAt)));
    return () => clearTimeout(timer);
  }, [firstSentAt]);

  const asked = firstSentAt !== null;
  const mayOverride = asked && (sends >= OVERRIDE_AFTER_SENDS || limited || waited);

  /** With a token in hand, carry on. The code is used up, so a retry repeats only this. */
  async function carryOn(token) {
    await lookUp(entry.mobile, token, { otpToken: token });
  }

  function startOver(failure) {
    if (onFailure(failure)) return true;
    if (failure !== 'otp_token_invalid' && failure !== 'otp_required') return false;
    update({ otpToken: null, otpOverridden: false, otpSends: NO_SENDS });
    setWaited(false);
    return false;
  }

  function earnToken(path, body) {
    run(async () => {
      let token = null;
      let overridden = false;
      try {
        const reply = await post(path, { mobile: entry.mobile, ...body });
        token = reply.otp_token;
        overridden = reply.overridden;
      } catch (caught) {
        // The client has just switched the OTP off, so go on without one.
        if (errorCode(caught) !== 'otp_not_required') throw caught;
      }
      update({ otpToken: token, otpOverridden: overridden });
      await carryOn(token);
    }, startOver);
  }

  function verify(event) {
    event.preventDefault();
    if (code.length !== OTP_LENGTH || busy) return;
    setCode('');
    setSentAgain(false);
    earnToken('/otp/verify', { otp: code });
  }

  function send() {
    setCode('');
    setSentAgain(false);
    run(async () => {
      const sent = await sendCode(entry.mobile, entry.otpSends, post);
      if (onFailure(sent.error)) return;
      update({ otpSends: sent.otpSends });
      setError(sent.error);
      setSentAgain(asked && sent.error === null);
    });
  }

  const back = () => go('mobile');

  if (entry.otpToken !== null) {
    return (
      <Screen title={t('otp.title')} error={error}>
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() => run(() => carryOn(entry.otpToken), startOver)}
        >
          {busy ? t('common.wait') : t('common.retry')}
        </button>
        <StepButtons busy={busy} onBack={back} onCancel={cancel} cancelLabel={cancelLabel} />
      </Screen>
    );
  }

  if (overriding) {
    return (
      <Override
        busy={busy}
        error={error}
        onSubmit={(body) => earnToken('/otp/override', body)}
        onBack={() => {
          setError(null);
          setOverriding(false);
        }}
      />
    );
  }

  return (
    <Screen title={t('otp.title')} error={error}>
      {asked && (
        <form onSubmit={verify} autoComplete="off">
          <p>{t('otp.help')}</p>
          <label className="field">
            {t('otp.label')}
            <input
              type="text"
              inputMode="numeric"
              className="code"
              autoComplete="off"
              maxLength={OTP_LENGTH}
              value={code}
              onChange={(event) => setCode(event.target.value.replace(/\D/g, ''))}
            />
          </label>
          <button type="submit" className="primary" disabled={code.length !== OTP_LENGTH || busy}>
            {busy ? t('common.wait') : t('entry.continue')}
          </button>
        </form>
      )}
      <p role="status">{sentAgain && t('otp.sentAgain')}</p>
      <button type="button" className={asked ? '' : 'primary'} disabled={busy} onClick={send}>
        {t(asked ? 'otp.sendAgain' : 'otp.send')}
      </button>
      {mayOverride && (
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setError(null);
            setOverriding(true);
          }}
        >
          {t('otp.override')}
        </button>
      )}
      <StepButtons busy={busy} onBack={back} onCancel={cancel} cancelLabel={cancelLabel} />
    </Screen>
  );
}

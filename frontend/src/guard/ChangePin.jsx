import { useState } from 'react';

import { saveAccessToken, sendSignedIn } from '../api/session.js';
import { useLanguage } from '../i18n/context.js';
import PinPad, { PIN_LENGTH } from './PinPad.jsx';
import Screen from './Screen.jsx';
import SignOutButton from './SignOutButton.jsx';
import { useAction } from './useAction.js';

const STEPS = ['current', 'next', 'repeat'];
const EMPTY = { current: '', next: '', repeat: '' };

/** Replaces a temporary PIN: the current one, then the new one twice. */
export default function ChangePin({ onChanged, onSignedOut }) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction();
  const [step, setStep] = useState('current');
  const [pins, setPins] = useState(EMPTY);

  function chooseAgain() {
    setPins({ ...pins, next: '', repeat: '' });
    setStep('next');
  }

  function submit(event) {
    event.preventDefault();
    if (pins[step].length !== PIN_LENGTH || busy) return;
    setError(null);
    if (step !== 'repeat') {
      setStep(STEPS[STEPS.indexOf(step) + 1]);
      return;
    }
    if (pins.next !== pins.repeat) {
      chooseAgain();
      setError('pin_mismatch');
      return;
    }
    run(
      async () => {
        const reply = await sendSignedIn('/auth/change-pin', {
          method: 'POST',
          body: { current_pin: pins.current, new_pin: pins.next },
        });
        saveAccessToken(reply.access_token);
        onChanged();
      },
      (failure) => {
        if (failure === 'pin_unchanged') chooseAgain();
        if (failure !== 'invalid_credentials') return false;
        // At sign-in this code also covers an unknown user; here only the PIN can be wrong.
        setPins(EMPTY);
        setStep('current');
        setError('current_pin_wrong');
        return true;
      },
    );
  }

  return (
    <Screen title={t('changePin.title')} error={error}>
      <p>{t('changePin.help')}</p>
      <form onSubmit={submit}>
        <PinPad
          label={t(`changePin.${step}`)}
          value={pins[step]}
          onChange={(value) => setPins({ ...pins, [step]: value })}
          disabled={busy}
        />
        <button
          type="submit"
          className="primary"
          disabled={pins[step].length !== PIN_LENGTH || busy}
        >
          {busy ? t('common.wait') : t(step === 'repeat' ? 'changePin.submit' : 'common.next')}
        </button>
      </form>
      <SignOutButton label={t('common.signOut')} disabled={busy} onSignedOut={onSignedOut} />
    </Screen>
  );
}

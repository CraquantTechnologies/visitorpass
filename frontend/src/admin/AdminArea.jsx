import { useCallback, useEffect, useState } from 'react';

import { adminSession } from '../api/adminSession.js';
import { AdminLanguageProvider } from '../i18n/LanguageProvider.jsx';
import Wordmark from '../ui/Wordmark.jsx';
import EnterCode from './EnterCode.jsx';
import Frame from './Frame.jsx';
import NewPassword from './NewPassword.jsx';
import RecoveryCodes from './RecoveryCodes.jsx';
import SetUpAuthenticator from './SetUpAuthenticator.jsx';
import SignIn from './SignIn.jsx';

// What the server says comes next, and the screen for it.
const STEPS = { set_password: NewPassword, set_up_totp: SetUpAuthenticator, code: EnterCode };

/**
 * The admin's screens, one at a time: signIn, step (one of STEPS), recovery, home. The pending
 * token, the authenticator's secret and the recovery codes stay in memory only.
 */
export default function AdminArea() {
  const [screen, setScreen] = useState(() => ({
    name: adminSession.hasStoredSession() ? 'home' : 'signIn',
  }));

  const signInAgain = useCallback((notice) => setScreen({ name: 'signIn', notice }), []);
  const onSignedIn = useCallback((tokens) => {
    adminSession.saveTokens(tokens);
    setScreen({ name: 'home' });
  }, []);

  useEffect(() => adminSession.onSessionEnd(signInAgain), [signInAgain]);

  /** Go to the step the server named. account is who is signing in, for the app's label. */
  const goOn = (reply, account) =>
    setScreen({ name: 'step', step: reply.next, pendingToken: reply.pending_token, account });

  function show() {
    switch (screen.name) {
      case 'step': {
        const Step = STEPS[screen.step];
        return (
          <Step
            pendingToken={screen.pendingToken}
            account={screen.account}
            onNext={(reply) => goOn(reply, screen.account)}
            onConfirmed={(reply) =>
              setScreen({
                name: 'recovery',
                pendingToken: reply.pending_token,
                codes: reply.recovery_codes,
              })
            }
            onSignedIn={onSignedIn}
            onRestart={signInAgain}
          />
        );
      }
      case 'recovery':
        return (
          <RecoveryCodes
            pendingToken={screen.pendingToken}
            codes={screen.codes}
            onSignedIn={onSignedIn}
            onRestart={signInAgain}
          />
        );
      case 'home':
        return <Frame onSignedOut={signInAgain} />;
      default:
        return <SignIn notice={screen.notice} onNext={goOn} />;
    }
  }

  return (
    <AdminLanguageProvider>
      {screen.name === 'home' ? (
        show()
      ) : (
        <div className="start">
          <p className="brand">
            <Wordmark />
          </p>
          {show()}
        </div>
      )}
    </AdminLanguageProvider>
  );
}

import { useCallback, useEffect, useState } from 'react';

import { hasStoredSession, onSessionEnd } from '../api/session.js';
import ChangePin from './ChangePin.jsx';
import Home from './Home.jsx';
import LoadStatus from './LoadStatus.jsx';
import OneTimeCode from './OneTimeCode.jsx';
import PickGate from './PickGate.jsx';
import SignIn from './SignIn.jsx';

/** The guard's screens, one at a time: signIn, code, loading, changePin, gates, home. */
export default function GuardArea() {
  const [screen, setScreen] = useState(() => ({ name: hasStoredSession() ? 'loading' : 'signIn' }));

  const signInAgain = useCallback((notice) => setScreen({ name: 'signIn', notice }), []);
  const load = useCallback(() => setScreen({ name: 'loading' }), []);
  const changePin = useCallback(() => setScreen({ name: 'changePin' }), []);
  const showStatus = useCallback(
    (status) => setScreen({ name: status.shift ? 'home' : 'gates', status }),
    [],
  );

  // Whichever call finds out that the session is over, the guard lands on sign-in.
  useEffect(() => onSessionEnd(signInAgain), [signInAgain]);

  switch (screen.name) {
    case 'code':
      return (
        <OneTimeCode
          login={screen.login}
          onSignedIn={load}
          onBack={(notice) =>
            setScreen({ name: 'signIn', notice, entered: screen.login.entered })
          }
        />
      );
    case 'loading':
      return <LoadStatus onStatus={showStatus} onPinChangeRequired={changePin} />;
    case 'changePin':
      return <ChangePin onChanged={load} onSignedOut={signInAgain} />;
    case 'gates':
      return <PickGate onStarted={load} onSignedOut={signInAgain} />;
    case 'home':
      return <Home status={screen.status} onSignedOut={signInAgain} />;
    default:
      return (
        <SignIn
          notice={screen.notice}
          entered={screen.entered}
          onPinAccepted={(login) => setScreen({ name: 'code', login })}
        />
      );
  }
}

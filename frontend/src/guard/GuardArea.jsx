import { useCallback, useEffect, useState } from 'react';

import { hasStoredSession, onSessionEnd } from '../api/session.js';
import ChangePin from './ChangePin.jsx';
import { newEntry } from './entry/draft.js';
import EntryFlow from './entry/EntryFlow.jsx';
import Home from './Home.jsx';
import LoadStatus from './LoadStatus.jsx';
import OneTimeCode from './OneTimeCode.jsx';
import PickGate from './PickGate.jsx';
import SignIn from './SignIn.jsx';

/**
 * The guard's screens, one at a time: signIn, code, loading, changePin, gates, onShift
 * (Home, or the entry of a visitor).
 */
export default function GuardArea() {
  const [screen, setScreen] = useState(() => ({ name: hasStoredSession() ? 'loading' : 'signIn' }));

  // The visitor being entered. It lives here, in memory only, so that it survives picking a gate
  // in the middle; signing out or a lost session drops it.
  const [entry, setEntry] = useState(null);

  const signInAgain = useCallback((notice) => {
    setEntry(null);
    setScreen({ name: 'signIn', notice });
  }, []);
  const load = useCallback(() => setScreen({ name: 'loading' }), []);
  const changePin = useCallback(() => setScreen({ name: 'changePin' }), []);
  const showStatus = useCallback(
    (status) => setScreen({ name: status.shift ? 'onShift' : 'gates', status }),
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
      return <PickGate notice={screen.notice} onStarted={load} onSignedOut={signInAgain} />;
    case 'onShift':
      return entry ? (
        <EntryFlow
          key={entry.key}
          entry={entry}
          setEntry={setEntry}
          gateName={screen.status.shift.gate_name}
          onNoShift={(notice) => setScreen({ name: 'gates', notice })}
        />
      ) : (
        <Home
          status={screen.status}
          onNewVisitor={() => setEntry(newEntry())}
          onSignedOut={signInAgain}
        />
      );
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

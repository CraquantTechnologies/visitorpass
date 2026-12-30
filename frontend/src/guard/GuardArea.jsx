import { useCallback, useEffect, useState } from 'react';

import { hasStoredSession, onSessionEnd } from '../api/session.js';
import { newWaitingList } from './approval/draft.js';
import WaitingForHost from './approval/WaitingForHost.jsx';
import ChangePin from './ChangePin.jsx';
import { newCheckOut } from './checkout/draft.js';
import CheckOutFlow from './checkout/CheckOutFlow.jsx';
import { newEntry } from './entry/draft.js';
import EntryFlow from './entry/EntryFlow.jsx';
import GuardBar from './GuardBar.jsx';
import Home from './Home.jsx';
import { newInsideList } from './inside/draft.js';
import WhoIsInside from './inside/WhoIsInside.jsx';
import LoadStatus from './LoadStatus.jsx';
import OneTimeCode from './OneTimeCode.jsx';
import PickGate from './PickGate.jsx';
import SignIn from './SignIn.jsx';

/**
 * The guard's screens, one at a time: signIn, code, loading, changePin, gates, onShift
 * (Home, or one task: the entry of a visitor, a check-out, the list of who is inside,
 * or the requests to hosts).
 */
export default function GuardArea() {
  const [screen, setScreen] = useState(() => ({ name: hasStoredSession() ? 'loading' : 'signIn' }));

  // What the guard is busy with. It lives here, in memory only, so that it survives picking a gate
  // in the middle; signing out or a lost session drops it.
  const [task, setTask] = useState(null);

  const signInAgain = useCallback((notice) => {
    setTask(null);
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

  function onShift(status) {
    const common = {
      gateName: status.shift.gate_name,
      onNoShift: (notice) => setScreen({ name: 'gates', notice }),
    };
    const home = () => setTask(null);
    const inside = () => setTask(newInsideList());

    switch (task?.kind) {
      case 'entry':
        return (
          <EntryFlow
            key={task.key}
            {...common}
            entry={task}
            setEntry={setTask}
            onCheckOut={() => setTask(newCheckOut({ mobile: task.mobile, resume: task }))}
          />
        );
      case 'checkOut':
        return (
          <CheckOutFlow
            key={task.key}
            {...common}
            draft={task}
            setTask={setTask}
            onInside={inside}
          />
        );
      case 'inside':
        return (
          <WhoIsInside
            key={task.key}
            draft={task}
            setTask={setTask}
            onNoShift={common.onNoShift}
            onHome={home}
          />
        );
      case 'waiting':
        return <WaitingForHost key={task.key} draft={task} setTask={setTask} onHome={home} />;
      default:
        return (
          <Home
            status={status}
            onNewVisitor={() => setTask(newEntry())}
            onCheckOut={() => setTask(newCheckOut())}
            onInside={inside}
            onWaiting={() => setTask(newWaitingList())}
            onSignedOut={signInAgain}
          />
        );
    }
  }

  function current() {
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
        return onShift(screen.status);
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

  return (
    <div className="guard">
      <GuardBar
        brand={screen.name !== 'signIn'}
        gateName={screen.name === 'onShift' ? screen.status.shift.gate_name : null}
      />
      {current()}
    </div>
  );
}

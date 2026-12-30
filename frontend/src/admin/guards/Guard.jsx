import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import Screen from '../../guard/Screen.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import { hostError, stateOf } from '../hosts/hosts.js';
import Question from '../hosts/Question.jsx';
import Status from '../Status.jsx';
import { useLoad } from '../useLoad.js';
import EditGuard from './EditGuard.jsx';

/**
 * One guard: what they are doing, details and number, PIN and backup code, and on or off.
 * newPin is the temporary PIN of a guard who was just added: { id, pin }, or null.
 */
export default function Guard({ id, newPin, onPin, onSaved }) {
  const { t } = useLanguage();
  const { search, state } = useLocation();
  const path = `/admin/users/${encodeURIComponent(id)}`;
  const {
    data: guard,
    busy: loading,
    error: loadError,
    reload,
  } = useLoad(() => adminSession.sendSignedIn(path));
  const { busy: saving, error, run } = useAction();
  const [done, setDone] = useState(state?.added ? 'admin.guards.added' : null);
  // Shown once: only here, so they are gone when the admin leaves.
  const [codes, setCodes] = useState(() => ({ pin: newPin?.id === id ? newPin.pin : null }));
  useEffect(() => onPin(null), [onPin]);

  /**
   * One request about this guard; send(way, options) has their path already. message says what was
   * saved, or null if no list shows it. onError as in useAction. The guard is read again, so the
   * screen shows what is saved.
   */
  const save = (request, message, onError) => {
    setDone(null);
    return run(async () => {
      try {
        await request((way, options) => adminSession.sendSignedIn(path + way, options));
      } catch (caught) {
        // Without a reply it may be saved all the same, so the lists must ask again.
        if (message && caught.status === 0) onSaved();
        throw caught;
      }
      setDone(message);
      if (message) onSaved();
      await reload();
    }, onError);
  };

  // An address that holds no ID at all.
  const notLoaded = loadError === 'validation_error' ? 'user_not_found' : loadError;
  const shown = error ?? notLoaded;
  const busy = loading || saving;
  return (
    <Screen title={guard ? guard.name : t('admin.guards.one')} error={shown && hostError(shown)}>
      <p>
        <Link to={{ pathname: '/admin/guards', search }}>{t('admin.guards.back')}</Link>
      </p>
      <p role="status">{done && t(done)}</p>
      {/* Also if the guard could not be read: the codes cannot be asked for again. */}
      {codes.pin && <Code kind="pin" code={codes.pin} />}
      {codes.backup && <Code kind="backup" code={codes.backup} />}
      {!guard && loading && <p>{t('common.wait')}</p>}
      {notLoaded && notLoaded !== 'user_not_found' && (
        <button type="button" className="primary" disabled={busy} onClick={reload}>
          {t('common.retry')}
        </button>
      )}
      {guard && (
        <>
          <Work guard={guard} />
          <EditGuard
            // Starts again from what is saved, but a new number does not clear what was typed.
            key={JSON.stringify([guard.name, guard.site_id])}
            guard={guard}
            busy={busy}
            onSave={save}
          />
          <NewCodes
            guard={guard}
            busy={busy}
            onSave={save}
            onCode={(kind, code) => setCodes((shownNow) => ({ ...shownNow, [kind]: code }))}
          />
          <OnOff
            guard={guard}
            busy={busy}
            onSave={save}
            // The server has cancelled it.
            onOff={() => setCodes((shownNow) => ({ ...shownNow, backup: null }))}
          />
        </>
      )}
    </Screen>
  );
}

function Code({ kind, code }) {
  const { t } = useLanguage();
  return (
    <section className="notice code-once">
      <h2>{t(`admin.guards.${kind}.title`)}</h2>
      <p className="secret">
        <strong>{code}</strong>
      </p>
      <p>{t(`admin.guards.${kind}.note`)}</p>
    </section>
  );
}

function Work({ guard }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const { shift, locked_until: lockedUntil } = guard;
  return (
    <section>
      <h2>{t('admin.guards.work')}</h2>
      <p>
        {t('admin.guards.userCode')}: {guard.user_code}
      </p>
      <p>
        {shift
          ? t('admin.guards.onShift', {
              gate: shift.gate_name,
              time: clock.formatTime(shift.started_at),
            })
          : t('admin.guards.notOnShift')}
      </p>
      {lockedUntil && (
        <p>{t('admin.guards.locked', { time: clock.formatTime(lockedUntil) })}</p>
      )}
      {guard.must_change_pin && <p>{t('admin.guards.mustChangePin')}</p>}
    </section>
  );
}

// The endpoint of each code, and the code's name in the reply.
const CODES = {
  pin: ['/reset-pin', 'temporary_pin'],
  backup: ['/backup-code', 'backup_code'],
};

function NewCodes({ guard, busy, onSave, onCode }) {
  const { t } = useLanguage();
  const [asking, setAsking] = useState(null); // 'pin' or 'backup'

  const make = () =>
    onSave(async (send) => {
      const [way, name] = CODES[asking];
      const reply = await send(way, { method: 'POST' });
      onCode(asking, reply[name]);
      setAsking(null);
    }, null);

  return (
    <section>
      <h2>{t('admin.guards.codes')}</h2>
      {!guard.active && <p className="hint">{t('admin.guards.codesOff')}</p>}
      {guard.active && asking && (
        <Question
          text={t(`admin.guards.${asking}.ask`, { name: guard.name })}
          yes={t(`admin.guards.${asking}.yes`)}
          busy={busy}
          onYes={make}
          onCancel={() => setAsking(null)}
        />
      )}
      {guard.active && !asking && (
        <div className="actions">
          {Object.keys(CODES).map((kind) => (
            <button key={kind} type="button" disabled={busy} onClick={() => setAsking(kind)}>
              {t(`admin.guards.${kind}`)}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function OnOff({ guard, busy, onSave, onOff }) {
  const { t } = useLanguage();
  const [asking, setAsking] = useState(null); // { last }: is no other guard of the site active?
  const action = guard.active ? 'switchOff' : 'switchOn';

  const change = () =>
    onSave(
      async (send) => {
        const body = asking.last ? { confirm_last_guard: true } : undefined;
        await send(guard.active ? '/disable' : '/enable', { method: 'POST', body });
        if (guard.active) onOff();
        setAsking(null);
      },
      'admin.hosts.saved',
      (code) => {
        // Since this page was read, the others were switched off or moved.
        if (code !== 'last_active_guard') return false;
        setAsking({ last: true });
        return true;
      },
    );

  const ask = t(`admin.guards.${action}.ask`, { name: guard.name });
  return (
    <section>
      <h2>{t('admin.hosts.state')}</h2>
      <p>
        <Status of={guard.active ? 'active' : 'off'}>{stateOf(t, guard)}</Status>
      </p>
      {asking ? (
        <Question
          key={String(asking.last)}
          text={asking.last ? `${ask} ${t('admin.guards.lastWarning')}` : ask}
          yes={t(asking.last ? 'admin.guards.switchOff.anyway' : `admin.hosts.${action}.yes`)}
          busy={busy}
          danger={guard.active}
          onYes={change}
          onCancel={() => setAsking(null)}
        />
      ) : (
        <button
          type="button"
          className={guard.active ? 'danger-text' : undefined}
          disabled={busy}
          onClick={() => setAsking({ last: guard.active && guard.last_active_at_site })}
        >
          {t(`admin.hosts.${action}`)}
        </button>
      )}
    </section>
  );
}

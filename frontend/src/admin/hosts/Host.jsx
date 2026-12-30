import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import { useAction } from '../../guard/useAction.js';
import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import Status from '../Status.jsx';
import { useLoad } from '../useLoad.js';
import DuplicateMobile from './DuplicateMobile.jsx';
import HostFields, { MobileField } from './HostFields.jsx';
import { changesOf, fieldsOf, hostError, lastDigits, stateOf } from './hosts.js';
import Question from './Question.jsx';

/** One host: details, number, and on or off. Each is saved on its own, with its own button. */
export default function Host({ id, onSaved }) {
  const { t } = useLanguage();
  const { search, state } = useLocation();
  const path = `/admin/hosts/${encodeURIComponent(id)}`;
  const { data: host, busy: loading, error: loadError, reload } = useLoad(() =>
    adminSession.sendSignedIn(path),
  );
  const { busy: saving, error, run } = useAction();
  const [done, setDone] = useState(state?.added ? 'admin.hosts.added' : null);

  /** onError as in useAction. The host is read again, so the screen shows what is saved. */
  const save = (body, onDone, onError) => {
    setDone(null);
    return run(async () => {
      await adminSession.sendSignedIn(path, { method: 'PATCH', body });
      onSaved();
      onDone?.();
      setDone('admin.hosts.saved');
      await reload();
    }, onError);
  };

  // An address that holds no ID at all.
  const notLoaded = loadError === 'validation_error' ? 'host_not_found' : loadError;
  const shown = error ?? notLoaded;
  const busy = loading || saving;
  return (
    <Screen title={host ? host.name : t('admin.hosts.one')} error={shown && hostError(shown)}>
      <p>
        <Link to={{ pathname: '/admin/hosts', search }}>{t('admin.hosts.back')}</Link>
      </p>
      <p role="status">{done && t(done)}</p>
      {!host && loading && <p>{t('common.wait')}</p>}
      {notLoaded && notLoaded !== 'host_not_found' && (
        <button type="button" className="primary" disabled={busy} onClick={reload}>
          {t('common.retry')}
        </button>
      )}
      {host && (
        <>
          <Details
            // Starts again from what is saved, but a new number does not clear what was typed.
            key={JSON.stringify(fieldsOf(host))}
            host={host}
            busy={busy}
            onSave={save}
          />
          <Mobile host={host} busy={busy} onSave={save} />
          <OnOff host={host} busy={busy} onSave={save} />
        </>
      )}
    </Screen>
  );
}

function Details({ host, busy, onSave }) {
  const { t } = useLanguage();
  const [values, setValues] = useState(() => fieldsOf(host));
  const changes = changesOf(host, values);
  return (
    <section>
      <h2>{t('admin.hosts.details')}</h2>
      <form
        className="host-form"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          onSave(changes);
        }}
      >
        <fieldset disabled={busy}>
          <HostFields values={values} onChange={setValues} ownSite={host.site_id} />
          <button
            type="submit"
            className="primary"
            disabled={Object.keys(changes).length === 0}
          >
            {t('admin.hosts.saveChanges')}
          </button>
        </fieldset>
      </form>
    </section>
  );
}

function Mobile({ host, busy, onSave }) {
  const { t } = useLanguage();
  const [mobile, setMobile] = useState('');
  const [question, setQuestion] = useState(null); // { body, other }

  const change = (value) => {
    setQuestion(null);
    setMobile(value);
  };
  const replace = (body) =>
    onSave(
      body,
      () => change(''),
      (code, caught) => {
        if (code !== 'host_mobile_in_use') return false;
        setQuestion({ body, other: caught.details });
        return true;
      },
    );

  return (
    <section>
      <h2>{t('admin.hosts.mobile')}</h2>
      <p>{lastDigits(t, host)}</p>
      <form
        className="host-form"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          setQuestion(null);
          replace({ mobile: mobile.trim() });
        }}
      >
        <fieldset disabled={busy}>
          <MobileField label="admin.hosts.newMobile" value={mobile} onChange={change} />
          <p className="hint">{t('admin.hosts.replaceHint')}</p>
          {!question && <button type="submit">{t('admin.hosts.replace')}</button>}
        </fieldset>
      </form>
      {question && (
        <DuplicateMobile
          other={question.other}
          busy={busy}
          onSave={() => replace({ ...question.body, confirm_duplicate: true })}
          onCancel={() => setQuestion(null)}
        />
      )}
    </section>
  );
}

function OnOff({ host, busy, onSave }) {
  const { t } = useLanguage();
  const [asking, setAsking] = useState(false);
  const action = host.active ? 'switchOff' : 'switchOn';
  return (
    <section>
      <h2>{t('admin.hosts.state')}</h2>
      <p>
        <Status of={host.active ? 'active' : 'off'}>{stateOf(t, host)}</Status>
      </p>
      {asking ? (
        <Question
          text={t(`admin.hosts.${action}.ask`, { name: host.name })}
          yes={t(`admin.hosts.${action}.yes`)}
          busy={busy}
          danger={host.active}
          onYes={() => onSave({ active: !host.active }, () => setAsking(false))}
          onCancel={() => setAsking(false)}
        />
      ) : (
        <button
          type="button"
          className={host.active ? 'danger-text' : undefined}
          disabled={busy}
          onClick={() => setAsking(true)}
        >
          {t(`admin.hosts.${action}`)}
        </button>
      )}
    </section>
  );
}

import { useEffect, useRef, useState } from 'react';

import { adminSession } from '../../api/adminSession.js';
import { errorCode } from '../../api/client.js';
import Screen from '../../guard/Screen.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';
import Question from '../hosts/Question.jsx';
import { useLoad } from '../useLoad.js';
import SettingField from './SettingField.jsx';
import {
  changedBetween,
  changesOf,
  consequencesOf,
  GROUPS,
  offsetText,
  reasonOf,
  shown,
  textOf,
} from './settings.js';

const PATH = '/admin/settings';
const load = () => adminSession.sendSignedIn(PATH);

/** The client's settings, for every site. Read when the screen opens, saved with one button. */
export default function Settings() {
  const { t } = useLanguage();
  const { data, error, reload } = useLoad(load);
  if (data) return <Form loaded={data} />;
  return (
    <Screen title={t('admin.settings.title')} error={error}>
      {error ? (
        <button type="button" className="primary" onClick={reload}>
          {t('common.retry')}
        </button>
      ) : (
        <p>{t('common.wait')}</p>
      )}
    </Screen>
  );
}

function Form({ loaded }) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction();
  // What the admin saw last. A change is compared with it here, and again by the server.
  const [settings, setSettings] = useState(loaded.settings);
  const [typed, setTyped] = useState({}); // only what was edited, as text
  const [asking, setAsking] = useState(false);
  const [saved, setSaved] = useState(false);
  const [invalid, setInvalid] = useState(null); // { setting, reason }
  const [changedByOthers, setChangedByOthers] = useState([]);
  const form = useRef(null);

  const changes = changesOf(settings, typed);
  const nothing = Object.keys(changes).length === 0;
  const consequences = consequencesOf(t, changes);

  // Once the fields work again. This also brings the field into view.
  useEffect(() => {
    if (invalid && !busy) form.current.querySelector('[aria-invalid="true"]')?.focus();
  }, [invalid, busy]);

  function edit(name, text) {
    // What was asked, refused or saved is no longer what the form says.
    setAsking(false);
    setInvalid(null);
    setError(null);
    setSaved(false);
    setTyped({ ...typed, [name]: text });
  }

  /** Somebody else's values replace what the admin typed over them; the other edits stay. */
  async function showNewValues() {
    const fresh = await load().catch(() => null);
    if (!fresh) return; // the next try gets the same refusal, and comes here again
    const others = changedBetween(settings, fresh.settings);
    const lost = others.map(([name]) => name);
    setSettings(fresh.settings);
    setTyped(Object.fromEntries(Object.entries(typed).filter(([name]) => !lost.includes(name))));
    setChangedByOthers(others);
  }

  function save() {
    setSaved(false);
    setInvalid(null);
    setChangedByOthers([]);
    return run(
      async () => {
        try {
          await adminSession.sendSignedIn(PATH, { method: 'PATCH', body: changes });
        } catch (caught) {
          if (errorCode(caught) === 'setting_changed') await showNewValues();
          throw caught;
        }
        const now = Object.entries(changes).map(([name, { value }]) => [
          name,
          { ...settings[name], value },
        ]);
        setSettings({ ...settings, ...Object.fromEntries(now) });
        setTyped({});
        setAsking(false);
        setSaved(true);
      },
      (code, caught) => {
        // Without a reply the question stays, so the same press can be tried again.
        if (code === 'setting_changed' || code === 'setting_invalid') setAsking(false);
        if (code === 'setting_invalid') setInvalid(caught.details);
        return false;
      },
    );
  }

  return (
    <Screen title={t('admin.settings.title')} error={error}>
      <p>{t('admin.settings.allSites')}</p>
      <p className="hint">{t('admin.settings.inAudit')}</p>
      <form
        ref={form}
        className="host-form groups"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          if (nothing) return;
          if (consequences.length > 0) setAsking(true);
          else save();
        }}
      >
        <fieldset disabled={busy}>
          {GROUPS.map((group) => (
            <section key={group.name}>
              <h2>{t(`admin.settings.group.${group.name}`)}</h2>
              {group.settings.map(({ name, note }) => (
                <SettingField
                  key={name}
                  name={name}
                  setting={settings[name]}
                  note={note}
                  text={typed[name] ?? textOf(settings[name].value)}
                  problem={invalid?.setting === name ? reasonOf(t, invalid, settings) : null}
                  onChange={(text) => edit(name, text)}
                />
              ))}
            </section>
          ))}
          <section>
            <h2>{t('admin.settings.group.shown')}</h2>
            <p>
              {t('admin.settings.offset', { offset: offsetText(loaded.display_utc_offset_minutes) })}
            </p>
            <p className="hint">{t('admin.settings.offset.note')}</p>
          </section>
          {changedByOthers.length > 0 && <ChangedByOthers changed={changedByOthers} />}
          <p role="status">{saved && t('admin.settings.saved')}</p>
          {!asking && (
            <button type="submit" className="primary" disabled={nothing}>
              {t('admin.hosts.saveChanges')}
            </button>
          )}
        </fieldset>
      </form>
      {asking && (
        <Question
          text={t('admin.settings.ask')}
          yes={t('admin.settings.yes')}
          busy={busy}
          onYes={save}
          onCancel={() => setAsking(false)}
        >
          <ul>
            {consequences.map((text) => (
              <li key={text}>{text}</li>
            ))}
          </ul>
        </Question>
      )}
    </Screen>
  );
}

function ChangedByOthers({ changed }) {
  const { t } = useLanguage();
  return (
    <div className="notice ask">
      <p>{t('admin.settings.changedByOthers')}</p>
      <ul>
        {changed.map(([name, from, to]) => (
          <li key={name}>
            {t('admin.settings.changedTo', {
              setting: t(`admin.settings.${name}`),
              from: shown(t, name, from),
              to: shown(t, name, to),
            })}
          </li>
        ))}
      </ul>
      <p>{t('admin.settings.othersKept')}</p>
    </div>
  );
}

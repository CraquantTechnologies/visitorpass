import { useState } from 'react';

import { useLanguage } from '../../i18n/context.js';
import DuplicateMobile from '../hosts/DuplicateMobile.jsx';
import { MobileField } from '../hosts/HostFields.jsx';
import { lastDigits } from '../hosts/hosts.js';
import Question from '../hosts/Question.jsx';
import GuardFields from './GuardFields.jsx';
import { changesOf } from './guards.js';

/**
 * The details and the number. "Save changes" saves everything that was typed, a new number too;
 * "Replace number" saves only the number. A move and a number in use each have a question. They
 * come one after the other, and the last request carries every answer.
 */
export default function EditGuard({ guard, busy, onSave }) {
  const { t } = useLanguage();
  const [values, setValues] = useState({ name: guard.name, site: guard.site_id });
  const [mobile, setMobile] = useState('');
  // { from, kind, body, other }: from is the form, body the request that waits for an answer.
  const [question, setQuestion] = useState(null);
  const changes = changesOf(guard, values);
  const changed = Object.keys(changes).length > 0;
  const number = mobile.trim() ? { mobile: mobile.trim() } : {};

  // What was asked about is no longer what the forms say.
  const edited = (set) => (value) => {
    setQuestion(null);
    set(value);
  };

  const send = (from, body) =>
    onSave(
      async (request) => {
        await request('', { method: 'PATCH', body });
        setQuestion(null);
        if (body.mobile) setMobile('');
      },
      'admin.hosts.saved',
      (code, caught) => {
        // The first one only if the other guards were switched off or moved meanwhile.
        const kind = { last_active_guard: 'last', guard_mobile_in_use: 'mobile' }[code];
        if (!kind) return false;
        setQuestion({ from, kind, body, other: caught.details });
        return true;
      },
    );

  function submitDetails(event) {
    event.preventDefault();
    const body = { ...changes, ...number };
    // Somebody who is switched off has no session and no shift to lose.
    if (changes.site_id && guard.active) {
      const kind = guard.last_active_at_site ? 'last' : 'move';
      setQuestion({ from: 'details', kind, body });
    } else send('details', body);
  }

  function ask(from) {
    if (question?.from !== from) return null;
    const { kind, body, other } = question;
    const answer = (more) => () => send(from, { ...body, ...more });
    const common = { busy, onCancel: () => setQuestion(null) };
    if (kind === 'mobile') {
      const onYes = answer({ confirm_duplicate: true });
      return <DuplicateMobile kind="guards" other={other} onSave={onYes} {...common} />;
    }
    const last = kind === 'last';
    const move = t('admin.guards.move.ask', { name: guard.name });
    return (
      <Question
        key={kind}
        text={last ? `${move} ${t('admin.guards.lastWarning')}` : move}
        yes={t(last ? 'admin.guards.move.anyway' : 'admin.guards.move.yes')}
        onYes={answer(last && { confirm_last_guard: true })}
        {...common}
      />
    );
  }

  return (
    <>
      <section>
        <h2>{t('admin.hosts.details')}</h2>
        <form className="host-form" autoComplete="off" onSubmit={submitDetails}>
          <fieldset disabled={busy}>
            <GuardFields values={values} onChange={edited(setValues)} ownSite={guard.site_id} />
            {changed && number.mobile && <p className="hint">{t('admin.guards.withNumber')}</p>}
            {!question && (
              <button type="submit" className="primary" disabled={!changed}>
                {t('admin.hosts.saveChanges')}
              </button>
            )}
          </fieldset>
        </form>
        {ask('details')}
      </section>
      <section>
        <h2>{t('admin.hosts.mobile')}</h2>
        <p>{lastDigits(t, guard)}</p>
        <form
          className="host-form"
          autoComplete="off"
          onSubmit={(event) => {
            event.preventDefault();
            send('mobile', number);
          }}
        >
          <fieldset disabled={busy}>
            <MobileField
              label="admin.hosts.newMobile"
              value={mobile}
              onChange={edited(setMobile)}
            />
            <p className="hint">{t('admin.guards.replaceHint')}</p>
            {!question && <button type="submit">{t('admin.hosts.replace')}</button>}
          </fieldset>
        </form>
        {ask('mobile')}
      </section>
    </>
  );
}

import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import { useAction } from '../../guard/useAction.js';
import Screen from '../../guard/Screen.jsx';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import DuplicateMobile from './DuplicateMobile.jsx';
import HostFields, { MobileField } from './HostFields.jsx';
import { hostError, toFields } from './hosts.js';

/** site is the one chosen in the filter when the form opens. Later it changes nothing here. */
export default function NewHost({ site, onSaved }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { search } = useLocation();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const [values, setValues] = useState(() => ({
    name: '',
    email: '',
    department: '',
    // Otherwise the admin must choose, so that "All sites" is never a mistake.
    site: choices.sites.some(({ id, active }) => id === site && active) ? site : '',
  }));
  const [mobile, setMobile] = useState('');
  const [question, setQuestion] = useState(null); // { body, other }

  const save = (body) =>
    run(
      async () => {
        const { id } = await adminSession.sendSignedIn('/admin/hosts', { method: 'POST', body });
        onSaved();
        // In place of the form, so that Back does not lead to it again.
        navigate({ pathname: `/admin/hosts/${id}`, search }, { replace: true, state: { added: true } });
      },
      (code, caught) => {
        if (code !== 'host_mobile_in_use') return false;
        setQuestion({ body, other: caught.details });
        return true;
      },
    );

  // What was asked about is no longer what the form says.
  const edited = (set) => (value) => {
    setQuestion(null);
    set(value);
  };

  return (
    <Screen title={t('admin.hosts.add')} error={error && hostError(error)}>
      <p>
        <Link to={{ pathname: '/admin/hosts', search }}>{t('admin.hosts.back')}</Link>
      </p>
      <form
        className="host-form"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          setQuestion(null);
          save({ ...toFields(values), mobile: mobile.trim() });
        }}
      >
        <fieldset disabled={busy}>
          <HostFields values={values} onChange={edited(setValues)}>
            <MobileField label="admin.hosts.mobile" value={mobile} onChange={edited(setMobile)} />
          </HostFields>
          {!question && (
            <button type="submit" className="primary">
              {t('admin.hosts.save')}
            </button>
          )}
        </fieldset>
      </form>
      {question && (
        <DuplicateMobile
          other={question.other}
          busy={busy}
          onSave={() => save({ ...question.body, confirm_duplicate: true })}
          onCancel={() => setQuestion(null)}
        />
      )}
    </Screen>
  );
}

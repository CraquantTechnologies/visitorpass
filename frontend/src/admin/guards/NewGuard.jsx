import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import Screen from '../../guard/Screen.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import Field from '../Field.jsx';
import DuplicateMobile from '../hosts/DuplicateMobile.jsx';
import { MobileField } from '../hosts/HostFields.jsx';
import { hostError } from '../hosts/hosts.js';
import GuardFields from './GuardFields.jsx';
import { USER_CODE } from './guards.js';

/**
 * site is the one chosen in the filter when the form opens. Later it changes nothing here.
 * onPin takes the temporary PIN to the guard's page: never through the address or its state, which
 * the browser stores.
 */
export default function NewGuard({ site, onSaved, onPin }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { search } = useLocation();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const [userCode, setUserCode] = useState('');
  const [values, setValues] = useState(() => ({
    name: '',
    site: choices.sites.some(({ id, active }) => id === site && active) ? site : '',
  }));
  const [mobile, setMobile] = useState('');
  const [question, setQuestion] = useState(null); // { body, other }

  const save = (body) =>
    run(
      async () => {
        let added;
        try {
          added = await adminSession.sendSignedIn('/admin/users', { method: 'POST', body });
        } catch (caught) {
          // Without a reply the guard may be there all the same, so the list must ask again.
          if (caught.status === 0) onSaved();
          throw caught;
        }
        onSaved();
        onPin({ id: added.id, pin: added.temporary_pin });
        // In place of the form, so that Back does not lead to it again.
        navigate(
          { pathname: `/admin/guards/${added.id}`, search },
          { replace: true, state: { added: true } },
        );
      },
      (code, caught) => {
        if (code !== 'guard_mobile_in_use') return false;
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
    <Screen title={t('admin.guards.add')} error={error && hostError(error)}>
      <p>
        <Link to={{ pathname: '/admin/guards', search }}>{t('admin.guards.back')}</Link>
      </p>
      <form
        className="host-form"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          setQuestion(null);
          save({
            user_code: userCode.trim(),
            name: values.name.trim(),
            mobile: mobile.trim(),
            site_id: values.site,
          });
        }}
      >
        <fieldset disabled={busy}>
          <Field
            label={t('admin.guards.userCode')}
            required
            pattern={USER_CODE}
            title={t('admin.guards.userCodeHint')}
            maxLength={30}
            autoComplete="off"
            aria-describedby="user-code-hint"
            value={userCode}
            onChange={edited(setUserCode)}
          />
          <p id="user-code-hint" className="hint">
            {t('admin.guards.userCodeHint')}
          </p>
          <GuardFields values={values} onChange={edited(setValues)}>
            <MobileField label="admin.hosts.mobile" value={mobile} onChange={edited(setMobile)} />
          </GuardFields>
          {!question && (
            <button type="submit" className="primary">
              {t('admin.guards.save')}
            </button>
          )}
        </fieldset>
      </form>
      {question && (
        <DuplicateMobile
          kind="guards"
          other={question.other}
          busy={busy}
          onSave={() => save({ ...question.body, confirm_duplicate: true })}
          onCancel={() => setQuestion(null)}
        />
      )}
    </Screen>
  );
}

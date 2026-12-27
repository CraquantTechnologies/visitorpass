import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import Field from './Field.jsx';
import { useStep } from './useStep.js';

/** Replaces a temporary password. The server checks the rules and says which one failed. */
export default function NewPassword({ pendingToken, onNext, onRestart }) {
  const { t } = useLanguage();
  const { busy, error, setError, post } = useStep(pendingToken, onRestart);
  const [password, setPassword] = useState('');
  const [repeated, setRepeated] = useState('');

  function submit(event) {
    event.preventDefault();
    if (!password || !repeated || busy) return;
    if (password !== repeated) {
      setPassword('');
      setRepeated('');
      setError('password_mismatch');
      return;
    }
    post('password', { new_password: password }, onNext, (code, caught) => {
      if (code !== 'password_too_weak') return false;
      setError(`password_${caught.details.reason}`);
      return true;
    });
  }

  return (
    <Screen title={t('admin.password.title')} error={error}>
      <p>{t('admin.password.help')}</p>
      <form onSubmit={submit}>
        <Field
          label={t('admin.password.new')}
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={setPassword}
        />
        <Field
          label={t('admin.password.repeat')}
          type="password"
          autoComplete="new-password"
          value={repeated}
          onChange={setRepeated}
        />
        <button type="submit" className="primary" disabled={!password || !repeated || busy}>
          {busy ? t('common.wait') : t('admin.password.submit')}
        </button>
      </form>
    </Screen>
  );
}

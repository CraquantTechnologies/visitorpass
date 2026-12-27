import { useState } from 'react';

import { send } from '../api/client.js';
import { savedTenantCode } from '../guard/device.js';
import Screen from '../guard/Screen.jsx';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';
import Field from './Field.jsx';

/** Step 1. notice is the reason the admin was brought back here, if any. */
export default function SignIn({ notice, onNext }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction(notice);
  const [tenantCode, setTenantCode] = useState(savedTenantCode);
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');

  const complete = tenantCode.trim() && login.trim() && password;

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    const tenant = tenantCode.trim().toLowerCase();
    const user = login.trim().toLowerCase();
    setPassword('');
    run(async () => {
      const reply = await send('/admin/auth/login', {
        method: 'POST',
        body: { tenant_code: tenant, user_code: user, password },
      });
      onNext(reply, `${user}@${tenant}`);
    });
  }

  return (
    <Screen title={t('admin.signIn.title')} error={error}>
      <form onSubmit={submit}>
        <Field
          label={t('admin.signIn.tenantCode')}
          maxLength={20}
          autoComplete="off"
          value={tenantCode}
          onChange={setTenantCode}
        />
        <Field
          label={t('admin.signIn.login')}
          maxLength={20}
          autoComplete="username"
          value={login}
          onChange={setLogin}
        />
        <Field
          label={t('admin.signIn.password')}
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={setPassword}
        />
        <button type="submit" className="primary" disabled={!complete || busy}>
          {busy ? t('common.wait') : t('admin.signIn.submit')}
        </button>
      </form>
      <p className="hint">{t('admin.signIn.lockHint')}</p>
    </Screen>
  );
}

import { useState } from 'react';

import Screen from '../guard/Screen.jsx';
import { useLanguage } from '../i18n/context.js';
import { CodeField } from './Field.jsx';
import QrCode from './QrCode.jsx';
import { useStep } from './useStep.js';

const inGroups = (secret) => secret.match(/.{1,4}/g).join(' ');

/**
 * Shows a new secret once and checks the app's first code. The secret is asked for with a button,
 * not on opening, because every request makes a new one and ends the one before.
 */
export default function SetUpAuthenticator({ pendingToken, account, onConfirmed, onRestart }) {
  const { t } = useLanguage();
  const [setup, setSetup] = useState(null); // { pending_token, secret, otpauth_uri }
  const { busy, error, post } = useStep(setup?.pending_token ?? pendingToken, onRestart);
  const [code, setCode] = useState('');

  function submit(event) {
    event.preventDefault();
    if (code.length !== 6 || busy) return;
    setCode('');
    post('totp/confirm', { code }, onConfirmed);
  }

  if (setup === null) {
    return (
      <Screen title={t('admin.setUp.title')} error={error}>
        <p>{t('admin.setUp.help')}</p>
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() => post('totp/start', {}, setSetup)}
        >
          {busy ? t('common.wait') : t('admin.setUp.start')}
        </button>
      </Screen>
    );
  }
  return (
    <Screen title={t('admin.setUp.title')} error={error}>
      <p>{t('admin.setUp.scan')}</p>
      <QrCode text={setup.otpauth_uri} label={t('admin.setUp.qr')} />
      <p>{t('admin.setUp.secretHelp', { account })}</p>
      <dl>
        <dt>{t('admin.setUp.secret')}</dt>
        <dd className="secret">{inGroups(setup.secret)}</dd>
      </dl>
      <p>{t('admin.setUp.link')}</p>
      <p>
        <a className="secret" href={setup.otpauth_uri}>
          {setup.otpauth_uri}
        </a>
      </p>
      <form onSubmit={submit} autoComplete="off">
        <CodeField label={t('admin.setUp.code')} value={code} onChange={setCode} />
        <button type="submit" className="primary" disabled={code.length !== 6 || busy}>
          {busy ? t('common.wait') : t('admin.setUp.submit')}
        </button>
      </form>
    </Screen>
  );
}

import { useState } from 'react';

import { signOut } from '../api/session.js';
import { useLanguage } from '../i18n/context.js';

export default function SignOutButton({ label, className, disabled = false, onSignedOut }) {
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);

  async function onClick() {
    setBusy(true);
    const confirmed = await signOut();
    onSignedOut(confirmed ? null : 'signout_unconfirmed');
  }

  return (
    <button type="button" className={className} disabled={disabled || busy} onClick={onClick}>
      {busy ? t('common.wait') : label}
    </button>
  );
}

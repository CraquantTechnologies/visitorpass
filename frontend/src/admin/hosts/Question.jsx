import { useEffect, useRef } from 'react';

import { useLanguage } from '../../i18n/context.js';

/** Asks before something is saved. The focus moves to it, so that a screen reader reads it. */
export default function Question({ text, yes, busy, onYes, onCancel, children }) {
  const { t } = useLanguage();
  const asked = useRef(null);
  useEffect(() => asked.current.focus(), []);
  return (
    <div className="notice">
      <p ref={asked} tabIndex={-1}>
        {text}
      </p>
      {children}
      <div className="actions">
        <button type="button" className="primary" disabled={busy} onClick={onYes}>
          {yes}
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          {t('common.cancel')}
        </button>
      </div>
    </div>
  );
}

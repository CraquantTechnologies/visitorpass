import { useEffect, useRef } from 'react';

import { useLanguage } from '../i18n/context.js';

/** Page frame. Moves focus to the title, so a screen reader notices the new screen. */
export default function Screen({ title, error, focusTitle = true, children }) {
  const { tError } = useLanguage();
  const heading = useRef(null);

  useEffect(() => {
    if (focusTitle) heading.current.focus();
  }, [focusTitle]);

  return (
    <main className="screen">
      <h1 ref={heading} tabIndex={-1}>
        {title}
      </h1>
      {/* Always present, so screen readers announce a message when it appears. */}
      <div role="alert" className="alert">
        {error && <p>{tError(error)}</p>}
      </div>
      {children}
    </main>
  );
}

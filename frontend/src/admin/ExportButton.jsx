import { useState } from 'react';

import { adminSession } from '../api/adminSession.js';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';

// 50,000 rows take longer than other requests.
const TIMEOUT_MS = 120_000;
// The browser reads the file only after the click.
const KEEP_MS = 60_000;

function save(file, name) {
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), KEEP_MS);
}

/**
 * The rows of these filters as a CSV from path, saved as name and the days. problem is why they
 * cannot be.
 */
export default function ExportButton({ path, name, hint, body, problem }) {
  const { t, tError } = useLanguage();
  const { busy, error, setError, run } = useAction();
  const [done, setDone] = useState(false);

  function download() {
    setDone(false);
    if (problem) {
      setError(problem);
      return;
    }
    run(async () => {
      // A POST, because the search text can be a name or a mobile.
      const file = await adminSession.sendSignedIn(path, {
        method: 'POST',
        body,
        reply: 'file',
        timeoutMs: TIMEOUT_MS,
      });
      save(file, `${name}-${body.date_from}-to-${body.date_to}.csv`);
      setDone(true);
    });
  }

  return (
    <div className="export">
      <button type="button" disabled={busy} onClick={download}>
        {busy ? t('common.wait') : t('admin.export.button')}
      </button>
      <p className="hint">{hint}</p>
      <div role="alert" className="alert">
        {error && <p>{tError(error)}</p>}
      </div>
      <p role="status">{done && t('admin.export.done')}</p>
    </div>
  );
}

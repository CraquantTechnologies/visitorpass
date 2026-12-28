import { useState } from 'react';

import { adminSession } from '../../api/adminSession.js';
import PhotoPreview from '../../guard/entry/PhotoPreview.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';

/**
 * The photo of the entry or of the exit. It is loaded only when asked for, because every look is
 * audited, and is gone when the screen closes.
 */
export default function VisitPhoto({ visitId, which }) {
  const { t, tError } = useLanguage();
  const { busy, error, run } = useAction();
  const [photo, setPhoto] = useState(null);

  const show = () =>
    run(async () =>
      setPhoto(
        await adminSession.sendSignedIn(
          `/admin/visits/${encodeURIComponent(visitId)}/photo/${which}`,
          { reply: 'file' },
        ),
      ),
    );

  return (
    <div>
      <h3>{t(`admin.photo.${which}`)}</h3>
      {photo ? (
        <PhotoPreview photo={photo} />
      ) : (
        <button type="button" disabled={busy} onClick={show}>
          {busy ? t('common.wait') : t(`admin.photo.show.${which}`)}
        </button>
      )}
      <div role="alert" className="alert">
        {error && <p>{tError(error)}</p>}
      </div>
    </div>
  );
}

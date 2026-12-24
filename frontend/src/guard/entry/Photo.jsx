import { useRef } from 'react';

import { sendSignedIn } from '../../api/session.js';
import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import { CONSENT_TEXT } from './consent.js';
import PhotoPreview from './PhotoPreview.jsx';
import { reencodePhoto } from './reencode.js';
import StepButtons from './StepButtons.jsx';

const UPLOAD_TIMEOUT_MS = 45_000;
const REFUSED = new Set(['photo_too_large', 'photo_type_invalid', 'photo_invalid']);

/** The notice comes first: the camera stays off until the visitor agrees. */
export default function Photo({ entry, update, go, cancel }) {
  const { t, language } = useLanguage();
  const { busy, error, run } = useAction(entry.notice);
  const input = useRef(null);

  function onFile(event) {
    const [file] = event.target.files;
    event.target.value = ''; // so the same file can be chosen again
    if (!file) return;
    run(async () => {
      update({ photo: null, photoToken: null });
      update({ photo: await reencodePhoto(file) });
    });
  }

  function use() {
    // Coming back to this screen: the photo is already on the server.
    if (entry.photoToken !== null) {
      go('details');
      return;
    }
    run(
      async () => {
        const body = new FormData();
        body.append('file', entry.photo, 'photo.jpg');
        const reply = await sendSignedIn('/photos', {
          method: 'POST',
          body,
          timeoutMs: UPLOAD_TIMEOUT_MS,
        });
        go('details', { photoToken: reply.photo_token });
      },
      (failure) => {
        if (REFUSED.has(failure)) update({ photo: null });
        return false;
      },
    );
  }

  return (
    <Screen title={t('photo.title')} error={error}>
      <p className="notice">{CONSENT_TEXT[language]}</p>
      <label className="tick">
        <input
          type="checkbox"
          checked={entry.consent}
          disabled={busy}
          onChange={(event) => update({ consent: event.target.checked })}
        />
        {t('photo.consent')}
      </label>
      {/* Opens the phone's own camera app. */}
      <input
        ref={input}
        hidden
        type="file"
        accept="image/*"
        capture="environment"
        disabled={!entry.consent || busy}
        onChange={onFile}
      />
      {entry.photo && <PhotoPreview photo={entry.photo} />}
      {entry.photo && (
        <button type="button" className="primary" disabled={!entry.consent || busy} onClick={use}>
          {busy ? t('common.wait') : t('photo.use')}
        </button>
      )}
      <button
        type="button"
        className={entry.photo ? '' : 'primary'}
        disabled={!entry.consent || busy}
        onClick={() => input.current.click()}
      >
        {t(entry.photo ? 'photo.retake' : 'photo.take')}
      </button>
      <StepButtons
        busy={busy}
        onBack={() => go(entry.visitors.length > 0 ? 'pick' : 'mobile')}
        onCancel={cancel}
      />
    </Screen>
  );
}

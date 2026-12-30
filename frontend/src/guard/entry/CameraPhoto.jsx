import { useRef } from 'react';

import { sendSignedIn } from '../../api/session.js';
import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import PhotoPreview from './PhotoPreview.jsx';
import { reencodePhoto } from './reencode.js';

const UPLOAD_TIMEOUT_MS = 45_000;
const REFUSED = new Set(['photo_too_large', 'photo_type_invalid', 'photo_invalid']);

async function upload(photo) {
  const body = new FormData();
  body.append('file', photo, 'photo.jpg');
  const reply = await sendSignedIn('/photos', {
    method: 'POST',
    body,
    timeoutMs: UPLOAD_TIMEOUT_MS,
  });
  return reply.photo_token;
}

/**
 * Take, look at and upload a photo. It is kept in the draft as photo and photoToken, so a retry
 * uploads it only once. onToken(token) goes on with it, and may be async. action is what
 * useAction returned; onFailure(code) may handle an error itself and then returns true.
 */
export default function CameraPhoto({
  draft,
  update,
  action: { busy, run },
  enabled = true,
  useLabel,
  onToken,
  onFailure = () => false,
}) {
  const { t } = useLanguage();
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
    run(
      async () => {
        // Coming back to this screen, or a retry: the photo is already on the server.
        const token = draft.photoToken ?? (await upload(draft.photo));
        update({ photoToken: token });
        await onToken(token);
      },
      (failure, caught) => {
        if (onFailure(failure, caught)) return true;
        if (REFUSED.has(failure)) update({ photo: null, photoToken: null });
        return false;
      },
    );
  }

  return (
    <>
      {/* Opens the phone's own camera app. */}
      <input
        ref={input}
        hidden
        type="file"
        accept="image/*"
        capture="environment"
        disabled={!enabled || busy}
        onChange={onFile}
      />
      {draft.photo && <PhotoPreview photo={draft.photo} />}
      {draft.photo && (
        <button type="button" className="primary" disabled={!enabled || busy} onClick={use}>
          {busy ? t('common.wait') : useLabel}
        </button>
      )}
      <button
        type="button"
        className={draft.photo ? '' : 'primary'}
        disabled={!enabled || busy}
        onClick={() => input.current.click()}
      >
        <Icon name="camera" />
        {t(draft.photo ? 'photo.retake' : 'photo.take')}
      </button>
    </>
  );
}

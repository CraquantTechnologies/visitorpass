import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import CameraPhoto from './CameraPhoto.jsx';
import { CONSENT_TEXT } from './consent.js';
import StepButtons from './StepButtons.jsx';

/** The notice comes first: the camera stays off until the visitor agrees. */
export default function Photo({ entry, update, go, cancel }) {
  const { t, language } = useLanguage();
  const action = useAction(entry.notice);

  return (
    <Screen title={t('photo.title')} error={action.error}>
      <p className="notice">{CONSENT_TEXT[language]}</p>
      <label className="tick">
        <input
          type="checkbox"
          checked={entry.consent}
          disabled={action.busy}
          onChange={(event) => update({ consent: event.target.checked })}
        />
        {t('photo.consent')}
      </label>
      <CameraPhoto
        draft={entry}
        update={update}
        action={action}
        enabled={entry.consent}
        useLabel={t('photo.use')}
        onToken={() => go('details')}
      />
      <StepButtons
        busy={action.busy}
        onBack={() => go(entry.visitors.length > 0 ? 'pick' : 'mobile')}
        onCancel={cancel}
      />
    </Screen>
  );
}

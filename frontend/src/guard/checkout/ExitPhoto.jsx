import { useLanguage } from '../../i18n/context.js';
import CameraPhoto from '../entry/CameraPhoto.jsx';
import StepButtons from '../entry/StepButtons.jsx';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';

/** After an override. The consent given at entry covers it (docs/decisions/0011). */
export default function ExitPhoto({ draft, update, go, cancel, onCheckOut, onFailure }) {
  const { t } = useLanguage();
  const action = useAction(draft.notice);
  return (
    <Screen title={t('out.photoTitle')} error={action.error}>
      <p>{t('out.photoHelp')}</p>
      <CameraPhoto
        draft={draft}
        update={update}
        action={action}
        useLabel={t('out.submit')}
        onToken={onCheckOut}
        onFailure={onFailure}
      />
      <StepButtons
        busy={action.busy}
        onBack={() => go('confirm')}
        onCancel={cancel}
        cancelLabel={t('common.cancel')}
      />
    </Screen>
  );
}

import { useLanguage } from '../../i18n/context.js';
import PhotoPreview from '../entry/PhotoPreview.jsx';
import StepButtons from '../entry/StepButtons.jsx';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';

const MINUTE_MS = 60_000;

function EntryPhoto({ photo, onLoad }) {
  const { t, tError } = useLanguage();
  if (photo?.file) return <PhotoPreview photo={photo.file} />;
  if (!photo?.error) return <p>{t('common.wait')}</p>;
  // Not in the alert: the visitor can be checked out without it.
  return (
    <>
      <p className="notice">{tError(photo.error)}</p>
      <button type="button" onClick={onLoad}>
        {t('out.loadPhoto')}
      </button>
    </>
  );
}

/** The card of the person who is leaving. Never shows the mobile. */
export default function Confirm({ draft, go, cancel, onLoadPhoto, onCheckOut, onFailure }) {
  const { t, formatTime } = useLanguage();
  const { busy, error, run } = useAction(draft.notice);
  const { visit } = draft;
  const minutes = Math.floor((draft.foundAt - new Date(visit.check_in_at)) / MINUTE_MS);

  function submit() {
    if (draft.otpOverridden && draft.photoToken === null) go('photo');
    else run(onCheckOut, onFailure);
  }

  return (
    <Screen title={t('out.confirm')} error={error}>
      <EntryPhoto photo={draft.entryPhotos[visit.visit_id]} onLoad={onLoadPhoto} />
      <p>{t('out.compare')}</p>
      <dl>
        <dt>{t('details.name')}</dt>
        <dd>{visit.visitor_name}</dd>
        {visit.visitor_company && (
          <>
            <dt>{t('details.company')}</dt>
            <dd>{visit.visitor_company}</dd>
          </>
        )}
        <dt>{t('details.type')}</dt>
        <dd>{t(`details.type.${visit.visitor_type}`)}</dd>
        <dt>{t('out.entryGate')}</dt>
        <dd>{visit.gate_name}</dd>
        <dt>{t('out.since')}</dt>
        <dd>
          <time dateTime={visit.check_in_at}>{formatTime(visit.check_in_at)}</time>
          {/* Below 0 the phone's clock is wrong. */}
          {minutes >= 0 &&
            ` (${t('out.duration', { hours: Math.floor(minutes / 60), minutes: minutes % 60 })})`}
        </dd>
        {visit.host_name && (
          <>
            <dt>{t('out.host')}</dt>
            <dd>{visit.host_name}</dd>
          </>
        )}
      </dl>
      <button type="button" className="primary" disabled={busy} onClick={submit}>
        {busy ? t('common.wait') : t('out.submit')}
      </button>
      <StepButtons
        busy={busy}
        onBack={() =>
          go(draft.visits.length > 1 ? 'pick' : 'mobile', {
            visit: null,
            photo: null,
            photoToken: null,
          })
        }
        onCancel={cancel}
        cancelLabel={t('common.cancel')}
      />
    </Screen>
  );
}

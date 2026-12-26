import { useLanguage } from '../../i18n/context.js';

/** Back one step, or drop everything entered so far. */
export default function StepButtons({ busy, onBack, onCancel, cancelLabel }) {
  const { t } = useLanguage();
  return (
    <>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
      <button type="button" className="link" disabled={busy} onClick={onCancel}>
        {cancelLabel ?? t('entry.cancel')}
      </button>
    </>
  );
}

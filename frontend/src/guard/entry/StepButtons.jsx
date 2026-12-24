import { useLanguage } from '../../i18n/context.js';

/** Back one step, or drop the whole entry. */
export default function StepButtons({ busy, onBack, onCancel }) {
  const { t } = useLanguage();
  return (
    <>
      <button type="button" disabled={busy} onClick={onBack}>
        {t('common.back')}
      </button>
      <button type="button" className="link" disabled={busy} onClick={onCancel}>
        {t('entry.cancel')}
      </button>
    </>
  );
}

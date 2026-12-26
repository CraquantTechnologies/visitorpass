import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';

/** An earlier try may have worked although its reply was lost. The list says which it is. */
export default function Unsure({ onResume, onInside, onHome }) {
  const { t } = useLanguage();
  return (
    <Screen title={t('out.title')} error="visit_maybe_closed">
      <button type="button" className="primary" onClick={onInside}>
        {t('home.inside')}
      </button>
      {onResume && (
        <button type="button" onClick={onResume}>
          {t('out.resume')}
        </button>
      )}
      <button type="button" onClick={onHome}>
        {t('pass.home')}
      </button>
    </Screen>
  );
}

import { useLanguage } from '../i18n/context.js';
import LanguageSwitch from '../i18n/LanguageSwitch.jsx';
import ThemeSwitch from '../theme/ThemeSwitch.jsx';
import Icon from './Icon.jsx';

/** A placeholder for a logo, made of text only. */
export function Wordmark() {
  return (
    <span className="wordmark">
      <span className="mark" aria-hidden="true">
        VP
      </span>
      <span className="word">VisitorPass</span>
    </span>
  );
}

/** Above every guard screen. The sign-in has a large wordmark of its own; the gate needs a shift. */
export default function GuardBar({ brand, gateName }) {
  const { t } = useLanguage();
  return (
    <header>
      <div className="top-bar">
        {brand && <Wordmark />}
        <ThemeSwitch compact />
        <LanguageSwitch />
      </div>
      {gateName && (
        <p className="gate-line">
          <Icon name="pin" />
          <span>
            {t('home.gate')}: {gateName}
          </span>
        </p>
      )}
    </header>
  );
}

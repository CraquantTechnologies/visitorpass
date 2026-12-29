import { useState } from 'react';

import { useLanguage } from '../i18n/context.js';
import { chooseTheme, shownTheme, THEMES } from './theme.js';

/** compact: the label is for screen readers only, where there is little room. */
export default function ThemeSwitch({ compact = false }) {
  const { t } = useLanguage();
  const [theme, setTheme] = useState(shownTheme);

  function choose(event) {
    chooseTheme(event.target.value);
    setTheme(event.target.value);
  }

  return (
    <label className={compact ? '' : 'field'}>
      <span className={compact ? 'visually-hidden' : ''}>{t('theme.label')}</span>
      <select value={theme} onChange={choose}>
        {THEMES.map((name) => (
          <option key={name} value={name}>
            {t(`theme.${name}`)}
          </option>
        ))}
      </select>
    </label>
  );
}

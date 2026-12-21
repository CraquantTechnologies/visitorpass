import { useLanguage } from './context.js';

export default function LanguageSwitch() {
  const { language, setLanguage, t } = useLanguage();
  return (
    <label>
      {t('language.label')}{' '}
      <select value={language} onChange={(event) => setLanguage(event.target.value)}>
        <option value="en">English</option>
        <option value="hi">हिन्दी</option>
      </select>
    </label>
  );
}

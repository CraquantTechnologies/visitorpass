import { useEffect, useState } from 'react';

import { LanguageContext } from './context.js';
import en from './en.js';
import hi from './hi.js';

const TEXTS = { en, hi };
const LOCALES = { en: 'en-IN', hi: 'hi-IN' };
const STORAGE_KEY = 'visitorpass.language';

function savedLanguage() {
  return localStorage.getItem(STORAGE_KEY) === 'hi' ? 'hi' : 'en';
}

export function LanguageProvider({ children }) {
  const [language, setLanguage] = useState(savedLanguage);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, language);
    document.documentElement.lang = language;
  }, [language]);

  // Fall back to English, then to the key, so a missing text is never blank.
  // {name} in a text is replaced by params.name.
  const t = (key, params = {}) =>
    (TEXTS[language][key] ?? en[key] ?? key).replace(/\{(\w+)\}/g, (match, name) =>
      String(params[name] ?? match),
    );

  // The plain message for an error code; one general message for codes nobody expected.
  const tError = (code) => t(`error.${code}` in en ? `error.${code}` : 'error.unknown');

  const formatTime = (iso) =>
    new Intl.DateTimeFormat(LOCALES[language], {
      day: 'numeric',
      month: 'short',
      hour: 'numeric',
      minute: '2-digit',
    }).format(new Date(iso));

  return (
    <LanguageContext.Provider value={{ language, setLanguage, t, tError, formatTime }}>
      {children}
    </LanguageContext.Provider>
  );
}

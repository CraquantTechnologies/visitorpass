import { useEffect, useState } from 'react';

import { LanguageContext } from './context.js';
import en from './en.js';
import hi from './hi.js';

const TEXTS = { en, hi };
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
  const t = (key) => TEXTS[language][key] ?? en[key] ?? key;

  return (
    <LanguageContext.Provider value={{ language, setLanguage, t }}>
      {children}
    </LanguageContext.Provider>
  );
}

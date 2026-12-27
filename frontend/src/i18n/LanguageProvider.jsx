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

  return (
    <LanguageContext.Provider value={{ language, setLanguage, ...textsIn(language) }}>
      {children}
    </LanguageContext.Provider>
  );
}

/**
 * For the admin area: English, whatever the guard on this device chose, and that choice stays as it
 * is. An error code with a text of its own for admins gets that one.
 */
export function AdminLanguageProvider({ children }) {
  const { t, tError, ...formats } = textsIn('en');
  const own = (code) => `admin.error.${code}`;
  const value = {
    language: 'en',
    t,
    tError: (code) => (own(code) in en ? t(own(code)) : tError(code)),
    ...formats,
  };
  return (
    <LanguageContext.Provider value={value}>
      <div lang="en">{children}</div>
    </LanguageContext.Provider>
  );
}

function textsIn(language) {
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

  const formatClock = (time) =>
    new Intl.DateTimeFormat(LOCALES[language], { hour: 'numeric', minute: '2-digit' }).format(time);

  /** Just the time if it is today, for example 3:30 pm; with the date on any other day. */
  const formatWaitTime = (iso) => {
    const time = new Date(iso);
    if (time.toDateString() !== new Date().toDateString()) return formatTime(iso);
    return formatClock(time);
  };

  /** Today, 3:45 pm or Tomorrow, 9:15 am; with the date on any other day. */
  const formatDayTime = (value) => {
    const time = new Date(value);
    const day = new Date();
    if (time.toDateString() === day.toDateString()) {
      return t('time.today', { time: formatClock(time) });
    }
    day.setDate(day.getDate() + 1);
    if (time.toDateString() === day.toDateString()) {
      return t('time.tomorrow', { time: formatClock(time) });
    }
    return formatTime(value);
  };

  return { t, tError, formatTime, formatWaitTime, formatDayTime };
}

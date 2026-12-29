// The theme: light, dark, or as the system says. Only a choice of light or dark is stored.
const STORAGE_KEY = 'visitorpass.theme'; // also in public/theme-init.js
const PAGE = { light: '#f7f9fc', dark: '#0b1220' }; // --page in tokens.css

export const THEMES = ['system', 'light', 'dark'];

export function savedTheme() {
  try {
    const theme = localStorage.getItem(STORAGE_KEY);
    return theme === 'light' || theme === 'dark' ? theme : 'system';
  } catch {
    return 'system';
  }
}

/** The theme on the screen now. It can differ from the saved one where the browser cannot store. */
export const shownTheme = () => document.documentElement.dataset.theme ?? 'system';

export function showTheme(theme) {
  if (theme === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  // The browser's own bar: one tag for each system setting.
  for (const tag of document.querySelectorAll('meta[name="theme-color"]')) {
    const system = tag.getAttribute('media')?.includes('dark') ? 'dark' : 'light';
    tag.content = PAGE[theme === 'system' ? system : theme];
  }
}

export function chooseTheme(theme) {
  showTheme(theme);
  try {
    if (theme === 'system') localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // It still holds until the page is closed.
  }
}

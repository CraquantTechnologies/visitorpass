import { act, render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { BrowserRouter } from 'react-router-dom';

import App from '../App.jsx';
import { LanguageProvider } from '../i18n/LanguageProvider.jsx';

export const TOKEN = 'Zk3-secret-host-token';

/** A time on the phone's own clock, some days from today. */
export function at(hours, minutes, days = 0) {
  const time = new Date();
  time.setDate(time.getDate() + days);
  time.setHours(hours, minutes, 0, 0);
  return time;
}

/** What the link is about, as POST /approval-link/view answers. */
export const linkView = (changes = {}) => ({
  visitor_name: 'Meera Nair',
  visitor_company: 'Nair Tools',
  purpose: 'Machine service',
  site_name: 'Pune plant',
  gate_name: 'Main gate',
  requested_at: at(15, 15).toISOString(),
  expires_at: at(15, 45).toISOString(),
  ...changes,
});

/** The whole app as main.jsx mounts it, opened with a real address. */
export function openHostLink(hash = `#${TOKEN}`) {
  window.history.replaceState(null, '', `/a/${hash}`);
  const user = userEvent.setup();
  const view = render(
    <StrictMode>
      <LanguageProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </LanguageProvider>
    </StrictMode>,
  );
  return { user, ...view };
}

/** Another link opened in the same tab: the browser changes the hash without a reload. */
export const openInSameTab = (token) =>
  act(async () => {
    window.location.hash = token;
    await new Promise((resolve) => setTimeout(resolve, 20));
  });

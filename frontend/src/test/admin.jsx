import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';

import App from '../App.jsx';
import { LanguageProvider } from '../i18n/LanguageProvider.jsx';

/**
 * The app at an address. address() is where it is now, state() is what the browser keeps with it,
 * back() is the browser's Back.
 */
export function openAdmin(path = '/admin') {
  const user = userEvent.setup();
  const at = { address: null, state: null, navigate: null };
  function Browser() {
    const { pathname, search, state } = useLocation();
    const navigate = useNavigate();
    return (
      <span
        hidden
        ref={() => {
          at.address = pathname + search;
          at.state = state;
          at.navigate = navigate;
        }}
      />
    );
  }
  const view = render(
    <StrictMode>
      <LanguageProvider>
        <MemoryRouter initialEntries={[path]}>
          <App />
          <Browser />
        </MemoryRouter>
      </LanguageProvider>
    </StrictMode>,
  );
  return {
    user,
    address: () => at.address,
    state: () => at.state,
    back: () => at.navigate(-1),
    ...view,
  };
}

export const atHome = () => screen.findByText('Asha Rao, Acme Forgings');

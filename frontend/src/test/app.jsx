import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StrictMode } from 'react';
import { MemoryRouter } from 'react-router-dom';

import App from '../App.jsx';
import { LanguageProvider } from '../i18n/LanguageProvider.jsx';
import { GUARD } from './fakeApi.js';

/** The whole app as main.jsx mounts it, StrictMode included. */
export function openApp() {
  const user = userEvent.setup();
  const view = render(
    <StrictMode>
      <LanguageProvider>
        <MemoryRouter initialEntries={['/guard']}>
          <App />
        </MemoryRouter>
      </LanguageProvider>
    </StrictMode>,
  );
  return { user, ...view };
}

export const heading = (name) => screen.findByRole('heading', { name });
export const button = (name) => screen.getByRole('button', { name });

export async function tapPin(user, pin) {
  for (const digit of pin) await user.click(button(digit));
}

export async function enterPin(user, { pin = GUARD.pin, tenant = GUARD.tenant } = {}) {
  await heading('Guard sign-in');
  const tenantField = screen.getByLabelText('Company code');
  const userField = screen.getByLabelText('User code');
  await user.clear(tenantField);
  await user.type(tenantField, tenant);
  await user.clear(userField);
  await user.type(userField, GUARD.user);
  await tapPin(user, pin);
  await user.click(button('Sign in'));
}

export async function signIn(user) {
  await enterPin(user);
  await user.type(await screen.findByLabelText('OTP'), GUARD.otp);
  await user.click(button('Continue'));
}

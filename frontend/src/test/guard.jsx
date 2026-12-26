import { screen, waitFor } from '@testing-library/react';
import { expect } from 'vitest';

import en from '../i18n/en.js';
import hi from '../i18n/hi.js';
import { button } from './app.jsx';

export const alertText = (text) =>
  waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(text));

export const noButton = (name) => expect(screen.queryByRole('button', { name })).toBeNull();

/** The message in English, then in Hindi after the switch. */
export async function alertInBoth(user, code) {
  await alertText(en[`error.${code}`]);
  await user.click(button('हिन्दी'));
  await alertText(hi[`error.${code}`]);
  await user.click(button('English'));
}

/** The Idempotency-Key of every request to a path. */
export const keysOf = (api, path) =>
  api.calls.filter((call) => call.path === path).map((call) => call.headers['Idempotency-Key']);

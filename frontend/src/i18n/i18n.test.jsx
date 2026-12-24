import { screen } from '@testing-library/react';
import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { expect, it } from 'vitest';

import { button, heading, openApp } from '../test/app.jsx';
import en from './en.js';
import hi from './hi.js';

const BACKEND = resolve(import.meta.dirname, '../../../backend/app');
const DEVANAGARI = /[\u0900-\u097F]/;

function backendErrorCodes() {
  const codes = new Set(['validation_error']); // the one code built in errors.py itself
  for (const file of readdirSync(BACKEND, { recursive: true })) {
    if (!file.endsWith('.py')) continue;
    const source = readFileSync(join(BACKEND, file), 'utf8');
    for (const [, code] of source.matchAll(/Refusal\(\s*\d+,\s*"(\w+)"/g)) codes.add(code);
  }
  return [...codes];
}

it('both languages have the same texts, none empty', () => {
  expect(Object.keys(hi).sort()).toEqual(Object.keys(en).sort());
  for (const text of [...Object.values(en), ...Object.values(hi)]) expect(text).not.toBe('');
});

it('both languages use the same placeholders', () => {
  const names = (text) => (text.match(/\{\w+\}/g) ?? []).sort();
  for (const key of Object.keys(en)) expect(names(hi[key]), key).toEqual(names(en[key]));
});

it('every backend error code has a message in both languages', () => {
  const codes = backendErrorCodes();
  expect(codes.length).toBeGreaterThanOrEqual(21);
  for (const code of codes) {
    expect(en, code).toHaveProperty([`error.${code}`]);
    expect(hi[`error.${code}`], code).toMatch(DEVANAGARI);
  }
});

it('switches language at once and remembers it', async () => {
  const { user, unmount } = openApp();
  await heading('Guard sign-in');
  await user.click(button('हिन्दी'));
  await heading('गार्ड साइन-इन');
  expect(document.documentElement.lang).toBe('hi');
  expect(button('हिन्दी')).toHaveAttribute('aria-pressed', 'true');
  unmount();

  openApp();
  await heading('गार्ड साइन-इन');
  expect(screen.getByLabelText('कंपनी कोड')).toBeVisible();
});

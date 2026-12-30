import { cleanup, screen } from '@testing-library/react';
import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../test/admin.jsx';
import { heading, openApp } from '../test/app.jsx';
import { installFakeApi } from '../test/fakeApi.js';
import { savedTheme, showTheme } from './theme.js';

const KEY = 'visitorpass.theme';
const root = document.documentElement;
const frontend = resolve(import.meta.dirname, '../..');
const read = (path) => readFileSync(join(frontend, path), 'utf8');

let api;
beforeEach(() => {
  api = installFakeApi();
  delete root.dataset.theme;
});
afterEach(() => {
  delete root.dataset.theme;
  document.head.querySelectorAll('meta[name="theme-color"]').forEach((tag) => tag.remove());
});

const theme = () => screen.findByLabelText('Theme');
/** What theme-init.js does before the app starts. */
const startPage = () => new Function(read('public/theme-init.js'))();

describe('the choice', () => {
  it('follows the system by default, and stores nothing', async () => {
    startPage();
    openApp();
    expect(await theme()).toHaveValue('system');
    expect([...(await theme()).options].map((option) => option.textContent)).toEqual([
      'System',
      'Light',
      'Dark',
    ]);
    expect(root).not.toHaveAttribute('data-theme');
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it.each(['Light', 'Dark'])('%s is shown at once and is there after a reload', async (name) => {
    const { user } = openApp();
    await user.selectOptions(await theme(), name);
    const value = name.toLowerCase();
    expect(root.dataset.theme).toBe(value);
    expect(localStorage.getItem(KEY)).toBe(value);

    cleanup();
    delete root.dataset.theme;
    startPage();
    expect(root.dataset.theme).toBe(value);
    openApp();
    expect(await theme()).toHaveValue(value);
  });

  it('System again forgets the choice', async () => {
    const { user } = openApp();
    await user.selectOptions(await theme(), 'Dark');
    await user.selectOptions(await theme(), 'System');
    expect(root).not.toHaveAttribute('data-theme');
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it('takes nothing else from the storage', () => {
    localStorage.setItem(KEY, 'purple');
    startPage();
    expect(root).not.toHaveAttribute('data-theme');
    expect(savedTheme()).toBe('system');
  });

  it('works until the page is closed where the browser cannot store it', async () => {
    const { user } = openApp();
    const select = await theme();
    const fail = (key) => {
      if (key === KEY) throw new DOMException('denied', 'SecurityError');
      return null;
    };
    for (const name of ['getItem', 'setItem', 'removeItem']) {
      vi.spyOn(Storage.prototype, name).mockImplementation(fail);
    }
    expect(startPage).not.toThrow();
    expect(savedTheme()).toBe('system');
    await user.selectOptions(select, 'Dark');
    expect(select).toHaveValue('dark');
    expect(root.dataset.theme).toBe('dark');
    cleanup();
    openApp();
    expect(await theme()).toHaveValue('dark');
    await user.selectOptions(await theme(), 'System');
    expect(root).not.toHaveAttribute('data-theme');
  });

  it('is in the admin header too, and shared with the guard screens', async () => {
    api.admin.resume();
    const { user } = openAdmin();
    await heading('Dashboard');
    await user.selectOptions(await theme(), 'Dark');
    cleanup();
    openApp();
    expect(await theme()).toHaveValue('dark');
  });

  it('colours the bar of the browser like the page', () => {
    const tags = read('index.html').match(/<meta name="theme-color"[^>]*>/g);
    document.head.insertAdjacentHTML('beforeend', tags.join(''));
    const colours = () =>
      [...document.head.querySelectorAll('meta[name="theme-color"]')].map((tag) => tag.content);
    const both = colours();
    const pages = [...read('src/theme/tokens.css').matchAll(/--page: (#\w+)/g)].map((m) => m[1]);
    expect(both).toEqual(pages.slice(0, 2));
    showTheme('dark');
    expect(colours()).toEqual([both[1], both[1]]);
    showTheme('light');
    expect(colours()).toEqual([both[0], both[0]]);
    showTheme('system');
    expect(colours()).toEqual(both);
  });
});

describe('the stylesheets', () => {
  /** The declarations of the block after this selector. */
  function tokens(selector) {
    const css = read('src/theme/tokens.css');
    const start = css.indexOf('{', css.indexOf(`${selector} {`));
    const block = css.slice(start + 1, css.indexOf('}', start));
    return Object.fromEntries(
      [...block.matchAll(/^\s*([\w-]+):\s*([^;]+);/gm)].map(([, name, value]) => [name, value]),
    );
  }

  it('have the same dark values for the system and for the choice', () => {
    const chosen = tokens(":root[data-theme='dark']");
    expect(chosen['--page']).toBe('#0b1220');
    expect(tokens(":root:not([data-theme='light'])")).toEqual(chosen);
    // Each colour of the light theme has a dark value.
    const light = Object.keys(tokens(':root')).filter((name) => !/^--(radius|space|font)/.test(name));
    expect(Object.keys(chosen)).toEqual(light);
  });

  it('use only tokens that exist, and no colour of their own', () => {
    const css = read('src/styles.css');
    const known = { ...tokens(':root'), '--target': '' };
    for (const [, name] of css.matchAll(/var\((--[\w-]+)\)/g)) expect(known).toHaveProperty([name]);
    expect(css.match(/#[0-9a-f]{3,8}\b(?=[;,\s)])|\b(?:rgb|hsl)a?\(/gi)).toBeNull();
  });

  it('leave no colour in a component but the QR code', () => {
    const files = readdirSync(join(frontend, 'src'), { recursive: true }).filter(
      (file) => /\.jsx$/.test(file) && !/\.test\./.test(file) && !file.endsWith('QrCode.jsx'),
    );
    expect(files.length).toBeGreaterThan(40);
    for (const file of files) {
      expect(read(join('src', file)), file).not.toMatch(/['"]#[0-9a-f]{3,8}['"]|\b(?:rgb|hsl)a?\(/i);
    }
  });

  it('keep every text readable: at least 4.5 to 1', () => {
    const luminance = (hex) =>
      [1, 3, 5]
        .map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
        .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
        .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
    const pairs = [
      ...['page', 'card', 'pressed'].flatMap((paper) => [`text ${paper}`, `accent-text ${paper}`]),
      ...['muted page', 'muted card', 'on-accent accent', 'card ok'],
      // Danger: the text of a quiet button, and of the red one.
      ...['bad card', 'bad page', 'bad-soft bad'],
      ...['ok', 'wait', 'bad', 'left'].map((name) => `${name} ${name}-soft`),
    ];
    for (const selector of [':root', ":root[data-theme='dark']"]) {
      const values = tokens(selector);
      for (const pair of pairs) {
        const [ink, paper] = pair.split(' ').map((name) => luminance(values[`--${name}`]));
        const contrast = (Math.max(ink, paper) + 0.05) / (Math.min(ink, paper) + 0.05);
        expect(contrast, `${selector} ${pair}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });
});

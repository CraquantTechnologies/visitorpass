import { screen, within } from '@testing-library/react';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import qrcode from 'qrcode-generator';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { hasStoredSession } from '../api/session.js';
import admin from '../i18n/admin.en.js';
import { atHome, openAdmin } from '../test/admin.jsx';
import { button, heading } from '../test/app.jsx';
import { ADMIN, ADMIN_REFRESH_KEY } from '../test/fakeAdminApi.js';
import { adminVisit } from '../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem, REFRESH_KEY } from '../test/fakeApi.js';
import { alertText, noButton } from '../test/guard.jsx';

let api;
beforeEach(() => {
  api = installFakeApi();
});

async function enterPassword(user, password = ADMIN.password) {
  await heading('Admin sign-in');
  for (const [label, text] of [
    ['Company code', ' ACME '],
    ['Login', 'Boss'],
    ['Password', password],
  ]) {
    await user.clear(screen.getByLabelText(label));
    await user.type(screen.getByLabelText(label), text);
  }
  await user.click(button('Next'));
}

async function enterCode(user, code = ADMIN.code) {
  await user.type(await screen.findByLabelText('Code (6 digits)'), code);
  await user.click(button('Sign in'));
}

async function choosePassword(user, password, repeated = password) {
  await user.type(await screen.findByLabelText('New password'), password);
  await user.type(screen.getByLabelText('New password again'), repeated);
  await user.click(button('Save password'));
}

/** From the temporary password to the authenticator's secret. */
async function showSecret(user) {
  api.admin.fresh();
  await enterPassword(user, ADMIN.temporary);
  await choosePassword(user, ADMIN.password);
  await user.click(await screen.findByRole('button', { name: 'I have the app' }));
  await screen.findByText('GEZD GNBV GY3T QOJQ GEZD GNBV GY3T QOJQ');
}

async function showRecoveryCodes(user) {
  await showSecret(user);
  await user.type(screen.getByLabelText('Code from the app (6 digits)'), ADMIN.code);
  await user.click(button('Check the code'));
  await heading('Save your recovery codes');
}

/** The dark squares of a drawn code as "row,column", without the border of 4. */
function darkSquares(svg) {
  const path = svg.querySelector('path').getAttribute('d');
  return [...path.matchAll(/M(\d+) (\d+)h1v1h-1z/g)].map(([, x, y]) => `${y - 4},${x - 4}`);
}

function expectedSquares(text) {
  const code = qrcode(0, 'M');
  code.addData(text);
  code.make();
  const all = [...Array(code.getModuleCount()).keys()];
  return all.flatMap((row) =>
    all.filter((column) => code.isDark(row, column)).map((column) => `${row},${column}`),
  );
}

describe('signing in', () => {
  it('takes the password, then the code, and shows the register', async () => {
    const { user } = openAdmin();
    await enterPassword(user);
    await heading('Enter your code');
    await enterCode(user);
    await atHome();
    await heading('Dashboard');
    expect(screen.queryByText(/Recovery codes left/)).toBeNull();
    expect(api.bodies('/admin/auth/login')).toEqual([
      { tenant_code: 'acme', user_code: 'boss', password: ADMIN.password },
    ]);
  });

  it('leaves out the space some apps put in a code', async () => {
    const { user } = openAdmin();
    await enterPassword(user);
    await enterCode(user, '402 817');
    await atHome();
  });

  it('a wrong password clears the field and says nothing about which part was wrong', async () => {
    const { user } = openAdmin();
    await enterPassword(user, 'nope');
    await alertText('Wrong company code, login or password.');
    expect(screen.getByLabelText('Password')).toHaveValue('');
    expect(screen.getByLabelText('Login')).toHaveValue('Boss');
    expect(screen.getByText(/After 5 wrong tries/)).toBeVisible();
  });

  it('a wrong code can be tried again', async () => {
    const { user } = openAdmin();
    await enterPassword(user);
    await enterCode(user, '000000');
    await alertText('This code is wrong or already used.');
    await enterCode(user);
    await atHome();
  });

  it('a recovery code signs in, and few codes left give a warning', async () => {
    api.admin.recoveryCodes = ADMIN.recoveryCodes.slice(0, 4);
    const { user } = openAdmin();
    await enterPassword(user);
    await user.click(await screen.findByRole('button', { name: /Use a recovery code/ }));
    await user.type(screen.getByLabelText('Recovery code'), 'WRONG');
    await user.click(button('Sign in'));
    await alertText('This recovery code is wrong or already used.');
    await user.type(screen.getByLabelText('Recovery code'), ADMIN.recoveryCodes[0]);
    await user.click(button('Sign in'));
    await atHome();
    expect(screen.getByText(/Recovery codes left: 3\./)).toBeVisible();
  });

  it.each([
    'account_locked',
    'account_blocked',
    'pending_token_expired',
    'wrong_step',
    'temporary_password_expired',
  ])('%s leads back to the password with its message', async (code) => {
    const { user } = openAdmin();
    await enterPassword(user);
    await screen.findByLabelText('Code (6 digits)');
    api.failNext('/admin/auth/verify', () => problem(401, code));
    await enterCode(user);
    await heading('Admin sign-in');
    await alertText(admin[`admin.error.${code}`]);
  });

  it('without a network the step stays, to be sent again', async () => {
    const { user } = openAdmin();
    await enterPassword(user);
    await screen.findByLabelText('Code (6 digits)');
    api.failNext('/admin/auth/verify', networkFailure);
    await enterCode(user);
    await alertText('No network.');
    await enterCode(user);
    await atHome();
  });
});

describe('the first sign-in', () => {
  it('chooses a password, sets up the app and saves the recovery codes', async () => {
    const { user } = openAdmin();
    await showRecoveryCodes(user);
    for (const code of ADMIN.recoveryCodes) expect(screen.getByText(code)).toBeVisible();
    // Not signed in, and the authenticator is not on, until the codes are saved.
    expect(sessionStorage.getItem(ADMIN_REFRESH_KEY)).toBeNull();
    expect(api.admin.enrolled).toBe(false);
    await user.click(button('I saved them'));
    await atHome();
    expect(screen.queryByText(ADMIN.recoveryCodes[0])).toBeNull();
    expect(api.count('/admin/auth/totp/start')).toBe(1);
  });

  it('shows the secret and the link as text, with the account', async () => {
    const { user } = openAdmin();
    await showSecret(user);
    expect(screen.getByText(/Account: boss@acme\./)).toBeVisible();
    const link = screen.getByRole('link');
    expect(link).toHaveTextContent(`otpauth://totp/VisitorPass:boss%40acme?secret=${ADMIN.secret}`);
    expect(link.getAttribute('href')).toBe(link.textContent);
  });

  it('draws the same link as a QR code in the page, with no picture to load', async () => {
    const { user, container } = openAdmin();
    await showSecret(user);
    const drawn = screen.getByRole('img', { name: 'QR code for the authenticator app' });
    expect(drawn.tagName).toBe('svg');
    expect(darkSquares(drawn)).toEqual(expectedSquares(screen.getByRole('link').textContent));
    expect(container.querySelector('img, canvas, iframe, object, image, use')).toBeNull();
    // The server made the secret; nothing carries it anywhere again.
    for (const call of api.calls) {
      expect(call.url).toMatch(/^\/api\/v1\/admin\/auth\//);
      expect(call.url + JSON.stringify(call.body)).not.toContain(ADMIN.secret);
      expect(JSON.stringify(call.body)).not.toContain('otpauth');
    }
  });

  it('refuses two different passwords, a short one and the same one', async () => {
    api.admin.fresh();
    const { user } = openAdmin();
    await enterPassword(user, ADMIN.temporary);
    await choosePassword(user, ADMIN.password, 'something else here');
    await alertText('The two passwords are not the same.');
    expect(api.count('/admin/auth/password')).toBe(0);
    await choosePassword(user, 'short');
    await alertText('Use at least 12 characters.');
    await user.clear(screen.getByLabelText('New password'));
    await user.clear(screen.getByLabelText('New password again'));
    await choosePassword(user, ADMIN.temporary);
    await alertText('The new password must be different');
  });

  it.each(['too_short', 'too_long', 'contains_name', 'too_simple'])(
    'has a text for the refusal %s',
    (reason) => expect(admin[`admin.error.password_${reason}`]).toBeTruthy(),
  );

  it('a wrong first code keeps the same secret', async () => {
    const { user } = openAdmin();
    await showSecret(user);
    await user.type(screen.getByLabelText('Code from the app (6 digits)'), '000000');
    await user.click(button('Check the code'));
    await alertText('This code is wrong or already used.');
    expect(screen.getByText(/GEZD GNBV/)).toBeVisible();
    expect(api.count('/admin/auth/totp/start')).toBe(1);
  });

  it('copies the codes, or says that it could not', async () => {
    const { user } = openAdmin();
    await showRecoveryCodes(user);
    await user.click(button('Copy the codes'));
    expect(await screen.findByText('Copied.')).toBeVisible();
    expect(await navigator.clipboard.readText()).toBe(ADMIN.recoveryCodes.join('\n'));
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    await user.click(button('Copy the codes'));
    expect(await screen.findByText(/did not copy them/)).toBeVisible();
  });

  it('if the last reply is lost, signing in with a code works', async () => {
    const { user } = openAdmin();
    await showRecoveryCodes(user);
    api.loseReply('/admin/auth/totp/finish');
    await user.click(button('I saved them'));
    await alertText('No network.');
    await user.click(button('I saved them'));
    await heading('Admin sign-in');
    await alertText('This step is already done');
    await enterPassword(user);
    await enterCode(user);
    await atHome();
  });
});

describe('the session', () => {
  it('survives a reload of the tab and is refreshed', async () => {
    api.admin.resume();
    openAdmin();
    await atHome();
    expect(api.count('/admin/auth/refresh')).toBe(1);
    expect(sessionStorage.getItem(ADMIN_REFRESH_KEY)).toBe(api.admin.session.refresh);
  });

  it('lands on the address that was opened, and sign-out leaves it', async () => {
    api.admin.visits = [adminVisit('visit-1')];
    const { user, address } = openAdmin('/admin/visits/visit-1');
    await enterPassword(user);
    await enterCode(user);
    await heading('Meera Nair');
    await user.click(button('Sign out'));
    await heading('Admin sign-in');
    expect(address()).toBe('/admin');
  });

  it('when it is over, shows the sign-in with a message', async () => {
    api.admin.resume();
    api.admin.session = null;
    openAdmin();
    await heading('Admin sign-in');
    await alertText('Your session has ended.');
    expect(sessionStorage.getItem(ADMIN_REFRESH_KEY)).toBeNull();
  });

  it('a network fault keeps it and offers a retry', async () => {
    api.admin.resume();
    api.offline = true;
    const { user } = openAdmin();
    await alertText('No network.');
    api.offline = false;
    await user.click(button('Try again'));
    await atHome();
  });

  it('sign-out ends it on the server and here', async () => {
    api.admin.resume();
    const { user } = openAdmin();
    await atHome();
    await user.click(button('Sign out'));
    await heading('Admin sign-in');
    expect(api.admin.session).toBeNull();
    expect(sessionStorage.length).toBe(0);
  });

  it('sign-out without a network says so', async () => {
    api.admin.resume();
    const { user } = openAdmin();
    await atHome();
    api.offline = true;
    await user.click(button('Sign out'));
    await alertText('You are signed out here, but the server could not be reached.');
    expect(sessionStorage.length).toBe(0);
  });

  it('is apart from a guard signed in on the same browser', async () => {
    api.resume();
    const guard = localStorage.getItem(REFRESH_KEY);
    api.admin.resume();
    const { user, unmount } = openAdmin();
    await atHome();
    await user.click(button('Sign out'));
    await heading('Admin sign-in');
    expect(localStorage.getItem(REFRESH_KEY)).toBe(guard);
    expect(hasStoredSession()).toBe(true);
    unmount();

    openAdmin('/guard');
    await heading('Pick your gate');
    expect(api.bodies('/auth/refresh')).toEqual([{ refresh_token: guard }]);
  });
});

describe('language and secrets', () => {
  it('has every menu item in reach on a narrow phone: the menu wraps', async () => {
    // The test browser has no layout, so this checks the rule. The look needs a real browser.
    const style = document.createElement('style');
    style.textContent = readFileSync(resolve(import.meta.dirname, '../styles.css'), 'utf8');
    document.head.append(style);
    try {
      api.admin.resume();
      openAdmin();
      await atHome();
      const menu = screen.getByRole('navigation', { name: 'Menu' });
      const items = within(menu).getAllByRole('link');
      expect(items.map((item) => item.textContent)).toEqual([
        'Dashboard',
        'Visits',
        'Hosts',
        'Guards',
        'Reports',
        'Audit',
        'Settings',
      ]);
      expect(getComputedStyle(menu)).toMatchObject({ display: 'flex', flexWrap: 'wrap' });
      for (const item of items) expect(item).toBeVisible();
    } finally {
      style.remove();
    }
  });

  it('is in English even where the guard chose Hindi, and keeps that choice', async () => {
    localStorage.setItem('visitorpass.language', 'hi');
    const { user } = openAdmin();
    noButton('English');
    await enterPassword(user, 'nope');
    await alertText('Wrong company code, login or password.');
    expect(screen.getByRole('main').closest('[lang]')).toHaveAttribute('lang', 'en');
    expect(localStorage.getItem('visitorpass.language')).toBe('hi');
  });

  it('keeps the language switch on the guard screens', async () => {
    openAdmin('/guard');
    await heading('Guard sign-in');
    expect(button('हिन्दी')).toBeVisible();
  });

  it('stores only the refresh token, and puts nothing secret in the console or an address', async () => {
    const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
      vi.spyOn(console, name).mockImplementation(() => {}),
    );
    const { user } = openAdmin();
    await showRecoveryCodes(user);
    await user.click(button('I saved them'));
    await atHome();

    expect(Object.entries({ ...sessionStorage })).toEqual([
      [ADMIN_REFRESH_KEY, api.admin.session.refresh],
    ]);
    const secrets = [
      ADMIN.temporary,
      ADMIN.password,
      ADMIN.code,
      ADMIN.secret,
      ...ADMIN.recoveryCodes,
      ...api.issued,
    ];
    const places = [
      JSON.stringify({ ...localStorage }),
      ...api.calls.map((call) => call.url),
      window.location.href,
      JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
    ];
    for (const secret of secrets) {
      for (const place of places) expect(place).not.toContain(secret);
    }
  });
});

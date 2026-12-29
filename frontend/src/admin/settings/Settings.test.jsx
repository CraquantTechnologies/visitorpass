import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../i18n/en.js';
import hi from '../../i18n/hi.js';
import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { NORTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';
import { alertText, noButton } from '../../test/guard.jsx';
import { offsetText } from './settings.js';

const PATH = '/admin/settings';
const CHECK_IN = 'OTP at check-in';
const CHECK_OUT = 'OTP at check-out';
const CODES = 'Allowed country codes';
const ANSWER = 'Time for the host’s answer, in minutes';
const SESSION = 'Guard session length, in hours';
const SAVE = 'Save changes';
const YES = 'Yes, save changes';
const SAVED = 'The changes are saved.';
const REMOVED = (codes) =>
  `Removed: ${codes}. New entries with such a number are refused at once. Visitors already inside can still check out.`;
const NEW_DEFAULT = (from, to) =>
  `The default code changes from ${from} to ${to}: the same typed digits become a different number, so returning visitors may not be found.`;

let api;
beforeEach(() => {
  api = installFakeApi();
  api.admin.resume();
});

const calls = (method) => api.calls.filter((c) => c.path === PATH && c.method === method);
const sent = () => calls('PATCH').map((call) => call.body);
const field = (label) => screen.getByLabelText(label);
const text = (value) => screen.findByText(value);
const store = (name, value) => {
  api.admin.settings[name].value = value;
};
const stored = (name) => api.admin.settings[name].value;

async function open(path = PATH) {
  const view = openAdmin(path);
  await heading('Settings');
  await screen.findByLabelText(CHECK_IN);
  return view;
}

async function type(user, label, value) {
  await user.clear(field(label));
  if (value) await user.type(field(label), value);
}

describe('looking', () => {
  it('loads once and sends nothing else without a press', async () => {
    const { user } = await open();
    await user.selectOptions(field(CHECK_IN), 'On');
    await type(user, SESSION, '8');
    await user.selectOptions(screen.getByLabelText('Site'), 'North plant');
    // A tick, in case something was about to be sent.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(api.calls.filter((call) => call.path === PATH)).toHaveLength(1);
    expect(calls('GET')).toHaveLength(1);
    // Another site changes nothing here, not even what was typed.
    expect(field(SESSION)).toHaveValue('8');
  });

  it('shows the value, the default and the limits of each setting, in groups', async () => {
    store('otp_at_check_out', true);
    store('allowed_country_codes', ['+971', '+91']);
    store('guard_session_hours', 8);
    await open();
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
      'OTP',
      'Mobile numbers',
      'Times',
      'Shown only',
    ]);
    for (const [label, value, about] of [
      [CHECK_IN, 'off', 'Saved now: Off. Default: Off.'],
      [CHECK_OUT, 'on', 'Saved now: On. Default: Off.'],
      [
        CODES,
        '+971, +91',
        'Saved now: +971, +91. Default: +91. From 1 to 10 codes, each a + and 1 to 3 digits, with commas between them.',
      ],
      [ANSWER, '30', 'Saved now: 30 minutes. Default: 30 minutes. From 5 to 1440 minutes.'],
      [SESSION, '8', 'Saved now: 8 hours. Default: 6 hours. From 1 to 12 hours.'],
    ]) {
      expect(field(label)).toHaveValue(value);
      expect(field(label)).toHaveAccessibleDescription(about);
    }
    for (const note of [
      'These settings apply to all sites, whatever the site filter says.',
      'The first one is the default code: it is used for a number typed without a code.',
      'A new time applies to links sent from then on.',
      'A new length applies from each guard’s next sign-in. To end a guard’s session now, use "Switch off" on the guard’s page.',
    ]) {
      expect(screen.getByText(note)).toBeVisible();
    }
  });

  it('says where the changes are listed, under the line about all sites', async () => {
    await open();
    const hint = screen.getByText('Changes to settings are listed in Audit under All sites.');
    expect(hint).toBeVisible();
    expect(hint.previousElementSibling).toHaveTextContent(/^These settings apply to all sites/);
  });

  it('shows the time offset, which cannot be edited', async () => {
    await open();
    const group = screen.getByRole('heading', { name: 'Shown only' }).closest('section');
    expect(within(group).getByText('Time offset: UTC+5:30')).toBeVisible();
    for (const role of ['textbox', 'combobox', 'spinbutton', 'button']) {
      expect(within(group).queryByRole(role)).toBeNull();
    }
    expect([330, 0, -210, 60].map(offsetText)).toEqual([
      'UTC+5:30',
      'UTC+0:00',
      'UTC-3:30',
      'UTC+1:00',
    ]);
  });

  it('can try again after a fault', async () => {
    api.failNext(PATH, networkFailure);
    const { user } = openAdmin(PATH);
    await alertText(/No network/);
    expect(screen.queryByLabelText(CHECK_IN)).toBeNull();
    await user.click(button('Try again'));
    await screen.findByLabelText(CHECK_IN);
  });

  it('a session that is over leads to the sign-in', async () => {
    const { user } = await open();
    api.admin.session = null;
    await type(user, SESSION, '8');
    await user.click(button(SAVE));
    await heading('Admin sign-in');
    expect(stored('guard_session_hours')).toBe(6);
  });
});

describe('saving', () => {
  it('sends only what changed, each with the value the admin saw', async () => {
    const { user } = await open();
    await type(user, SESSION, ' 8 ');
    await type(user, ANSWER, '45');
    await type(user, CODES, '+91,+971');
    await user.click(button(SAVE));
    await text(SAVED);
    expect(sent()).toEqual([
      {
        guard_session_hours: { value: 8, expected_value: 6 },
        approval_expiry_minutes: { value: 45, expected_value: 30 },
        // Another code at the end is no risk, so there was no question.
        allowed_country_codes: { value: ['+91', '+971'], expected_value: ['+91'] },
      },
    ]);
    // What is saved now is what the next change is compared with, without another look.
    expect(field(SESSION)).toHaveAccessibleDescription(/Saved now: 8 hours/);
    expect(button(SAVE)).toBeDisabled();
    await type(user, SESSION, '9');
    expect(screen.queryByText(SAVED)).toBeNull();
    await user.click(button(SAVE));
    await text(SAVED);
    expect(sent()[1]).toEqual({ guard_session_hours: { value: 9, expected_value: 8 } });
    expect(calls('GET')).toHaveLength(1);
  });

  it('sends nothing when nothing changed', async () => {
    const { user } = await open();
    expect(button(SAVE)).toBeDisabled();
    // Typed, but the same value; and changed, but back again.
    await type(user, CODES, ' +91 , ');
    await user.selectOptions(field(CHECK_IN), 'On');
    await user.selectOptions(field(CHECK_IN), 'Off');
    expect(button(SAVE)).toBeDisabled();
    await user.type(field(SESSION), '{Enter}');
    expect(sent()).toEqual([]);
  });

  it('a lost reply can be tried again', async () => {
    const { user } = await open();
    await type(user, SESSION, '8');
    api.loseReply(PATH);
    await user.click(button(SAVE));
    await alertText(/No network/);
    expect(field(SESSION)).toHaveValue('8');
    await user.click(button(SAVE));
    await text(SAVED);
    expect(sent()[1]).toEqual(sent()[0]);
  });
});

describe('the question before a risky change', () => {
  const listed = () => {
    const box = button(YES).closest('.notice');
    return within(box)
      .getAllByRole('listitem')
      .map((item) => item.textContent);
  };
  const pick = (label, value) => (user) => user.selectOptions(field(label), value);
  const codes = (value) => (user) => type(user, CODES, value);

  it.each([
    [
      'OTP at check-in on',
      {},
      pick(CHECK_IN, 'On'),
      ['OTP at check-in is turned on: every new visitor needs an OTP to enter.'],
    ],
    [
      'OTP at check-in off',
      { otp_at_check_in: true },
      pick(CHECK_IN, 'Off'),
      ['OTP at check-in is turned off: visitors enter without an OTP.'],
    ],
    [
      'OTP at check-out on',
      {},
      pick(CHECK_OUT, 'On'),
      ['OTP at check-out is turned on: visitors already inside need an OTP to leave.'],
    ],
    [
      'OTP at check-out off',
      { otp_at_check_out: true },
      pick(CHECK_OUT, 'Off'),
      ['OTP at check-out is turned off: visitors leave without an OTP, also those already inside.'],
    ],
    [
      'a code removed',
      { allowed_country_codes: ['+91', '+971', '+44'] },
      codes('+91'),
      [REMOVED('+971, +44')],
    ],
    [
      'another default code',
      { allowed_country_codes: ['+91', '+971'] },
      codes('+971, +91'),
      [NEW_DEFAULT('+91', '+971')],
    ],
    [
      'the default code replaced',
      {},
      codes('+971'),
      [REMOVED('+91'), NEW_DEFAULT('+91', '+971')],
    ],
  ])('%s: says what follows, and Cancel sends nothing', async (_, before, change, expected) => {
    for (const [name, value] of Object.entries(before)) store(name, value);
    const { user } = await open();
    await change(user);
    await user.click(button(SAVE));
    expect(screen.getByText('Save these changes? They apply at once.')).toHaveFocus();
    expect(listed()).toEqual(expected);
    noButton(SAVE);
    await user.click(button('Cancel'));
    noButton(YES);
    expect(sent()).toEqual([]);

    await user.click(button(SAVE));
    await user.click(button(YES));
    await text(SAVED);
    noButton(YES);
    expect(sent()).toHaveLength(1);
  });

  it('is one question for all, and one request with the harmless changes too', async () => {
    const { user } = await open();
    await user.selectOptions(field(CHECK_IN), 'On');
    await user.selectOptions(field(CHECK_OUT), 'On');
    await type(user, CODES, '+971');
    await type(user, SESSION, '8');
    await user.click(button(SAVE));
    expect(listed()).toHaveLength(4);
    expect(sent()).toEqual([]);
    await user.click(button(YES));
    await text(SAVED);
    expect(sent()).toEqual([
      {
        otp_at_check_in: { value: true, expected_value: false },
        otp_at_check_out: { value: true, expected_value: false },
        allowed_country_codes: { value: ['+971'], expected_value: ['+91'] },
        guard_session_hours: { value: 8, expected_value: 6 },
      },
    ]);
  });

  it('goes away with any edit, also of another setting', async () => {
    const { user } = await open();
    await user.selectOptions(field(CHECK_IN), 'On');
    await user.click(button(SAVE));
    expect(button(YES)).toBeVisible();
    await user.type(field(SESSION), '0');
    noButton(YES);
    expect(button(SAVE)).toBeEnabled();
    expect(sent()).toEqual([]);
  });

  it('stays after a network fault, for another try', async () => {
    const { user } = await open();
    await user.selectOptions(field(CHECK_IN), 'On');
    await user.click(button(SAVE));
    api.failNext(PATH, networkFailure);
    await user.click(button(YES));
    await alertText(/No network/);
    await user.click(button(YES));
    await text(SAVED);
    expect(stored('otp_at_check_in')).toBe(true);
  });
});

describe('changed by somebody else', () => {
  it('shows the new values, says what changed and keeps the other edits', async () => {
    const { user } = await open();
    await type(user, SESSION, '8');
    await type(user, ANSWER, '45');
    store('guard_session_hours', 10);
    store('allowed_country_codes', ['+91', '+44']);
    await user.click(button(SAVE));
    await alertText('Somebody else changed a setting in the meantime. Nothing of yours was saved.');
    const changed = screen.getByText('Changed by somebody else:').closest('.notice');
    expect(
      within(changed)
        .getAllByRole('listitem')
        .map((item) => item.textContent),
    ).toEqual([
      'Allowed country codes: was +91, is now +91, +44.',
      'Guard session length, in hours: was 6 hours, is now 10 hours.',
    ]);
    expect(field(SESSION)).toHaveValue('10');
    expect(field(CODES)).toHaveValue('+91, +44');
    expect(field(ANSWER)).toHaveValue('45');
    expect(calls('GET')).toHaveLength(2);
    expect(stored('approval_expiry_minutes')).toBe(30);

    // The rest is saved only with another press, and the notice has done its work.
    expect(sent()).toHaveLength(1);
    await user.click(button(SAVE));
    await text(SAVED);
    expect(sent()[1]).toEqual({ approval_expiry_minutes: { value: 45, expected_value: 30 } });
    expect(screen.queryByText('Changed by somebody else:')).toBeNull();
    expect(stored('guard_session_hours')).toBe(10);
  });

  it('asks again about a risky change that is still there', async () => {
    const { user } = await open();
    await user.selectOptions(field(CHECK_IN), 'On');
    await type(user, SESSION, '8');
    store('guard_session_hours', 10);
    await user.click(button(SAVE));
    await user.click(button(YES));
    await alertText(/Somebody else changed a setting/);
    noButton(YES);
    expect(field(CHECK_IN)).toHaveValue('on');
    await user.click(button(SAVE));
    await user.click(button(YES));
    await text(SAVED);
    expect(sent()[1]).toEqual({ otp_at_check_in: { value: true, expected_value: false } });
  });

  it('keeps the form if the new values cannot be read, and tries again later', async () => {
    const { user } = await open();
    await type(user, SESSION, '8');
    store('guard_session_hours', 10);
    const refused = { setting: 'guard_session_hours', current_value: 10 };
    api.failNext(PATH, () => problem(409, 'setting_changed', refused), networkFailure);
    await user.click(button(SAVE));
    await alertText(/Somebody else changed a setting/);
    expect(field(SESSION)).toHaveValue('8');
    await user.click(button(SAVE));
    await waitFor(() => expect(field(SESSION)).toHaveValue('10'));
    expect(stored('guard_session_hours')).toBe(10);
  });
});

describe('a value the server refuses', () => {
  const many = Array.from({ length: 11 }, (_, i) => `+${20 + i}`);
  it.each([
    [SESSION, '', 'enter a whole number.'],
    [SESSION, '6.5', 'enter a whole number.'],
    [SESSION, '13', 'enter a number from 1 to 12.'],
    [ANSWER, '4', 'enter a number from 5 to 1440.'],
    [CODES, '+91, 44', 'a country code is a + and 1 to 3 digits, such as +91.'],
    [CODES, '+91, +44, +44', 'a country code is there twice.'],
    [CODES, '', 'enter at least one country code.'],
    [CODES, ['+91', ...many].join(' '), 'enter at most 10 country codes.'],
  ])('%s "%s": says why and keeps the form', async (label, value, reason) => {
    const { user } = await open();
    await type(user, label, value);
    await user.selectOptions(field(CHECK_IN), 'On');
    await user.click(button(SAVE));
    await user.click(button(YES));
    await alertText('A value cannot be used. Nothing was saved.');
    expect(screen.getByText(`${label}: ${reason}`)).toBeVisible();
    expect(field(label)).toHaveValue(value);
    expect(field(label)).toBeInvalid();
    expect(field(label)).toHaveAccessibleDescription(new RegExp(reason.slice(0, 20)));
    await waitFor(() => expect(field(label)).toHaveFocus());
    expect(field(CHECK_IN)).toHaveValue('on');
    expect(stored('otp_at_check_in')).toBe(false);
    noButton(YES);

    await user.type(field(label), '1');
    expect(screen.queryByText(`${label}: ${reason}`)).toBeNull();
    expect(field(label)).toBeValid();
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  });

  it('has words for a reason it does not know', async () => {
    const { user } = await open();
    const reply = { setting: 'guard_session_hours', reason: 'unknown' };
    api.failNext(PATH, () => problem(422, 'setting_invalid', reply));
    await type(user, SESSION, '8');
    await user.click(button(SAVE));
    await text(`${SESSION}: this cannot be saved. Open this page again and retry.`);
  });
});

it('keeps setting values out of addresses, storage and the console', async () => {
  const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
    vi.spyOn(console, name).mockImplementation(() => {}),
  );
  const { user, address, state } = await open(`${PATH}?site=${NORTH}`);
  await type(user, CODES, '+91, +971');
  await type(user, ANSWER, '1234');
  await user.click(button(SAVE));
  await text(SAVED);
  await type(user, ANSWER, '9876');
  await user.click(button(SAVE));
  await alertText(/cannot be used/);

  expect(address()).toBe(`${PATH}?site=${NORTH}`);
  for (const call of api.calls.filter(({ path }) => path === PATH)) {
    expect(call.url).toMatch(/\/api\/v1\/admin\/settings$/);
  }
  const places = [
    window.location.href,
    JSON.stringify([state(), window.history.state]),
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
  ];
  for (const place of places) {
    for (const value of ['971', '1234', '9876']) expect(place).not.toContain(value);
  }
  expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);
});

it('the guard’s hint about mobiles names no country, in both languages', () => {
  expect(en['mobile.help']).toBe(
    'Type the number. For another country, start with + and the country code.',
  );
  expect(hi['mobile.help']).toMatch(/\+/);
  for (const hint of [en['mobile.help'], hi['mobile.help']]) {
    expect(hint).not.toMatch(/India|भारत|इंडिया|\d/);
  }
});

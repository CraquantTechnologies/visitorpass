import { screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { NORTH, SOUTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';
import { alertText, noButton } from '../../test/guard.jsx';

const LIST = '/admin/guards';
const PAGE = '/admin/guards/user-g1';
const USERS = '/admin/users';
const ONE = '/admin/users/user-g1';
const EAST = 'site-east';
const LAST = 'No other guard of this site is active: nobody could work at its gates.';
const MOVE = 'Move Ravi to another site? They are signed out and their open shift ends at once.';
const OFF =
  'Switch off Ravi? They are signed out, their open shift ends and an unused backup code stops working, all at once.';
const IN_USE = 'Sunita already has this mobile number.';
const SITE = 'Guard’s site';
const NUMBER = 'New mobile number';

let api;
let ravi;
let sunita;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.choices.sites.push({ id: EAST, name: 'East plant', active: true });
  [ravi, sunita] = api.admin.guards;
});
afterEach(() => vi.useRealTimers());

const isWrite = ({ method, path }) =>
  method !== 'GET' && path.startsWith(USERS) && path !== `${USERS}/search`;
const writes = () => api.calls.filter(isWrite);
const lastWrite = () => writes().at(-1);
const field = (label) => screen.getByLabelText(label);
const text = (value) => screen.findByText(value);
const gone = (value) => expect(screen.queryByText(value)).toBeNull();
const pick = (user, label, name) => user.selectOptions(field(label), name);
const optionsOf = (label) => [...field(label).options].map((option) => option.textContent);
const press = async (user, name) => user.click(await screen.findByRole('button', { name }));

async function type(user, label, value) {
  await user.clear(field(label));
  if (value) await user.type(field(label), value);
}

describe('adding a guard', () => {
  async function openForm(path = `${LIST}/new`) {
    const view = openAdmin(path);
    await heading('Add guard');
    return view;
  }

  async function fill(user, changes = {}) {
    const typed = { code: 'Asif-7', name: 'Asif Khan', mobile: '98123 45679', site: 'North plant' };
    const { code, name, mobile, site } = { ...typed, ...changes };
    await type(user, 'User code', code);
    await type(user, 'Name', name);
    await type(user, 'Mobile', mobile);
    if (site) await pick(user, SITE, site);
  }

  it('sends one request with the button, and shows the PIN once on the guard’s page', async () => {
    const { user, address, state, back } = openAdmin(`${LIST}?state=off`);
    await heading('Guards');
    await user.click(screen.getByRole('link', { name: 'Add guard' }));
    await heading('Add guard');
    await fill(user, { code: ' Asif-7 ', name: ' Asif Khan ' });
    expect(writes()).toEqual([]);
    await user.click(button('Save guard'));
    await heading('Asif Khan');
    expect(writes()).toHaveLength(1);
    expect(lastWrite()).toMatchObject({ path: USERS, method: 'POST' });
    expect(lastWrite().body).toEqual({
      user_code: 'Asif-7',
      name: 'Asif Khan',
      mobile: '98123 45679',
      site_id: NORTH,
    });
    const [pin] = api.admin.codesMade;
    expect(screen.getByText('Guard added.')).toBeVisible();
    expect(screen.getByText(pin)).toBeVisible();
    expect(screen.getByText(/Give it to the guard now\. It is shown only once/)).toBeVisible();
    expect(address()).toBe(`${LIST}/user-new-4?state=off`);
    expect(state()).toEqual({ added: true });
    expect(screen.getByText('User code: asif-7')).toBeVisible();
    expect(screen.getByText(/Has a temporary PIN/)).toBeVisible();

    // Back is the list, not the filled form, and the list is asked for again.
    const lists = api.count(`${USERS}/search`);
    back();
    await heading('Guards');
    await waitFor(() => expect(api.count(`${USERS}/search`)).toBe(lists + 1));
    gone(pin);
    await user.click(button('Clear filters'));
    await user.click(await screen.findByRole('link', { name: 'Asif Khan' }));
    await heading('Asif Khan');
    gone(pin);
    gone('Temporary PIN');
    // The filter of the devices knows the new guard too.
    await user.click(screen.getByRole('link', { name: 'Back to the guards' }));
    await user.click(await screen.findByRole('link', { name: 'Devices' }));
    await heading('Devices');
    expect(optionsOf('Guard')).toContain('Asif Khan');
  });

  it('shows the PIN even if the page behind it cannot be read', async () => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(`${USERS}/user-new-4`, networkFailure);
    await user.click(button('Save guard'));
    await alertText(/No network/);
    const [pin] = api.admin.codesMade;
    expect(screen.getByText(pin)).toBeVisible();
    await user.click(button('Try again'));
    await heading('Asif Khan');
    expect(screen.getByText(pin)).toBeVisible();
  });

  it('needs a site, and there is no "All sites"', async () => {
    const { user } = await openForm();
    expect(field(SITE)).toHaveValue('');
    expect(optionsOf(SITE)).toEqual(['Choose a site', 'North plant', 'East plant']);
    await fill(user, { site: null });
    await user.click(button('Save guard'));
    expect(writes()).toEqual([]);
  });

  it('starts at the site of the filter, unless that is no longer active', async () => {
    const { user, unmount } = await openForm(`${LIST}/new?site=${NORTH}`);
    expect(field(SITE)).toHaveValue(NORTH);
    // Another site in the filter changes nothing that was typed or chosen.
    await type(user, 'Name', 'Asif');
    await pick(user, 'Site', 'East plant');
    expect(field('Name')).toHaveValue('Asif');
    expect(field(SITE)).toHaveValue(NORTH);
    unmount();
    await openForm(`${LIST}/new?site=${SOUTH}`);
    expect(field(SITE)).toHaveValue('');
  });

  it.each([{ code: '' }, { code: 'a' }, { code: 'asif khan' }, { name: '' }, { mobile: '' }])(
    'does not send %o',
    async (changes) => {
      const { user } = await openForm();
      await fill(user, changes);
      await user.click(button('Save guard'));
      expect(writes()).toEqual([]);
    },
  );

  it('a user code in use has a clear message, and the form stays', async () => {
    const { user } = await openForm();
    await fill(user, { code: 'RAVI' });
    await user.click(button('Save guard'));
    await alertText(
      'This user code is already used. Choose another one, or look for the guard in the list: your last try may have been saved.',
    );
    expect(field('Name')).toHaveValue('Asif Khan');
    expect(field('Mobile')).toHaveValue('98123 45679');
    await type(user, 'User code', 'asif');
    await user.click(button('Save guard'));
    await heading('Asif Khan');
  });

  it('after a lost reply the guard is found in the list', async () => {
    const { user } = await openForm();
    await fill(user);
    api.loseReply(USERS);
    await user.click(button('Save guard'));
    await alertText(/No network/);
    await user.click(button('Save guard'));
    await alertText(/look for the guard in the list/);
    await user.click(screen.getByRole('link', { name: 'Back to the guards' }));
    await user.click(await screen.findByRole('link', { name: 'Asif Khan' }));
    await heading('Asif Khan');
    gone(api.admin.codesMade[0]);
  });

  it('a mobile in use is a question, and "Save anyway" sends the same again', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '9876511111' });
    await user.click(button('Save guard'));
    expect(await text('Imran (switched off) already has this mobile number.')).toHaveFocus();
    expect(screen.getByRole('link', { name: 'Open that guard' })).toHaveAttribute(
      'href',
      `${LIST}/user-g3`,
    );
    noButton('Save guard');
    const first = lastWrite().body;
    // Cancel or any edit takes the question away.
    await user.click(button('Cancel'));
    noButton('Save anyway');
    await user.click(button('Save guard'));
    await text(/^Imran/);
    await pick(user, SITE, 'East plant');
    noButton('Save anyway');
    await pick(user, SITE, 'North plant');
    await user.click(button('Save guard'));
    await press(user, 'Save anyway');
    await heading('Asif Khan');
    expect(writes()).toHaveLength(4);
    expect(lastWrite().body).toEqual({ ...first, confirm_duplicate: true });
  });

  it('shows errors in words, and never repeats the number', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '12345' });
    await user.click(button('Save guard'));
    await alertText('This mobile number is not correct. Check it and try again.');
    expect(screen.getByRole('alert')).not.toHaveTextContent('12345');
    await type(user, 'Mobile', '9812345679');
    api.admin.choices.sites[0].active = false;
    await user.click(button('Save guard'));
    await alertText('This site is not available. Choose another site.');
    api.failNext(USERS, () => problem(422, 'country_code_not_allowed'));
    await user.click(button('Save guard'));
    await alertText('Numbers from this country are not accepted here.');
  });
});

async function openGuard(path = PAGE) {
  const view = openAdmin(path);
  await heading('Ravi');
  return view;
}

describe('an open guard', () => {
  it('is read once, and shows what they are doing and the end of the mobile only', async () => {
    Object.assign(ravi, {
      shift: { id: 's', gate_id: 'gate-n1', gate_name: 'Main gate', started_at: '2026-12-28T02:30:00Z' },
      locked_until: '2026-12-28T04:40:00Z',
      must_change_pin: true,
    });
    const { container } = await openGuard();
    expect(api.count(ONE)).toBe(1);
    expect(screen.getByText(/^On shift at Main gate since 28 Dec 2026, 8:00 am$/)).toBeVisible();
    expect(screen.getByText(/^Locked until 28 Dec 2026, 10:10 am after/)).toBeVisible();
    expect(screen.getByText(/Has a temporary PIN/)).toBeVisible();
    expect(screen.getByText('••••2345')).toBeVisible();
    expect(field(NUMBER)).toHaveValue('');
    expect(field(NUMBER)).toHaveAttribute('autocomplete', 'off');
    expect(container.innerHTML).not.toContain('98765');
    expect(writes()).toEqual([]);
  });

  it('says nothing about a lock or a temporary PIN if there is none', async () => {
    await openGuard();
    expect(screen.getByText('Not on shift')).toBeVisible();
    gone(/Locked until/);
    gone(/Has a temporary PIN/);
  });

  it('sends only the changed fields', async () => {
    const { user } = await openGuard();
    expect(button('Save changes')).toBeDisabled();
    await type(user, 'Name', 'Ravi Kumar');
    expect(writes()).toEqual([]);
    await user.click(button('Save changes'));
    await heading('Ravi Kumar');
    expect(screen.getByText('Saved.')).toBeVisible();
    expect(writes()).toHaveLength(1);
    expect(lastWrite()).toMatchObject({ path: ONE, method: 'PATCH' });
    expect(lastWrite().body).toEqual({ name: 'Ravi Kumar' });
    await waitFor(() => expect(button('Save changes')).toBeDisabled());
  });

  it('a new number is sent alone, and what was typed elsewhere stays', async () => {
    const { user } = await openGuard();
    await user.click(button('Replace number'));
    expect(writes()).toEqual([]);
    await type(user, 'Name', 'Ravi Kumar');
    await type(user, NUMBER, '98123 45679');
    await user.click(button('Replace number'));
    expect(await text('••••5679')).toBeVisible();
    expect(lastWrite().body).toEqual({ mobile: '98123 45679' });
    expect(field(NUMBER)).toHaveValue('');
    expect(field('Name')).toHaveValue('Ravi Kumar');
    expect(button('Save changes')).toBeEnabled();
  });

  it('asks before it saves a number that is in use', async () => {
    const { user } = await openGuard();
    await type(user, NUMBER, '9876500000');
    await user.click(button('Replace number'));
    await text(IN_USE);
    await user.type(field(NUMBER), '1');
    noButton('Save anyway');
    await type(user, NUMBER, '9876500000');
    await user.click(button('Replace number'));
    await press(user, 'Save anyway');
    expect(await text('••••0000')).toBeVisible();
    expect(lastWrite().body).toEqual({ mobile: '9876500000', confirm_duplicate: true });
    noButton('Save anyway');
  });

  it('shows errors in words, and keeps what was typed', async () => {
    const { user } = await openGuard();
    await type(user, NUMBER, '12345');
    await user.click(button('Replace number'));
    await alertText('This mobile number is not correct. Check it and try again.');
    expect(screen.getByRole('alert')).not.toHaveTextContent('12345');
    expect(field(NUMBER)).toHaveValue('12345');
  });

  it('says when there is no such guard, and can try again after a fault', async () => {
    const { unmount } = openAdmin(`${LIST}/nobody`);
    await alertText('This user was not found.');
    noButton('Try again');
    unmount();
    api.failNext(ONE, networkFailure);
    const { user } = openAdmin(PAGE);
    await alertText(/No network/);
    await user.click(button('Try again'));
    await heading('Ravi');
  });

  it('another site in the filter goes back to the list', async () => {
    const { user, address } = await openGuard(`${PAGE}?state=active`);
    await pick(user, 'Site', 'North plant');
    await heading('Guards');
    expect(address()).toBe(`${LIST}?state=active&site=${NORTH}`);
  });

  it('a session that is over leads to the sign-in', async () => {
    const { user } = await openGuard();
    api.admin.session = null;
    await user.click(button('Reset PIN'));
    await user.click(button('Yes, reset PIN'));
    await heading('Admin sign-in');
    expect(api.admin.codesMade).toEqual([]);
  });
});

describe('moving to another site', () => {
  async function chooseEast(user) {
    await pick(user, SITE, 'East plant');
    await user.click(button('Save changes'));
  }

  it('warns first that it ends the session and the shift', async () => {
    const { user } = await openGuard();
    await type(user, 'Name', 'Ravi Kumar');
    await chooseEast(user);
    expect(screen.getByText(MOVE)).toHaveFocus();
    noButton('Save changes');
    expect(writes()).toEqual([]);
    await user.click(button('Cancel'));
    expect(field(SITE)).toHaveValue(EAST);
    expect(field('Name')).toHaveValue('Ravi Kumar');
    await user.click(button('Save changes'));
    await user.click(button('Yes, move'));
    await heading('Ravi Kumar');
    expect(writes()).toHaveLength(1);
    expect(lastWrite().body).toEqual({ name: 'Ravi Kumar', site_id: EAST });
    expect(field(SITE)).toHaveValue(EAST);
  });

  it('of the last active guard has its warning before the first try', async () => {
    sunita.active = false;
    const { user } = await openGuard();
    await chooseEast(user);
    expect(screen.getByText(`${MOVE} ${LAST}`)).toHaveFocus();
    expect(writes()).toEqual([]);
    await user.click(button('Move anyway'));
    await text('Saved.');
    expect(writes()).toHaveLength(1);
    expect(lastWrite().body).toEqual({ site_id: EAST, confirm_last_guard: true });
  });

  it('asks again if the others were switched off meanwhile', async () => {
    const { user } = await openGuard();
    sunita.active = false;
    await chooseEast(user);
    await user.click(button('Yes, move'));
    expect(await text(`${MOVE} ${LAST}`)).toHaveFocus();
    expect(writes()).toHaveLength(1);
    await user.click(button('Move anyway'));
    await text('Saved.');
    expect(lastWrite().body).toEqual({ site_id: EAST, confirm_last_guard: true });
  });

  it('with a number in use has one question after the other, and sends both answers', async () => {
    const { user } = await openGuard();
    sunita.active = false;
    await type(user, 'Name', 'Ravi Kumar');
    await type(user, NUMBER, '9876500000');
    expect(screen.getByText('The new mobile number typed below is saved too.')).toBeVisible();
    await chooseEast(user);
    await user.click(button('Yes, move'));
    await press(user, 'Move anyway');
    expect(await text('Sunita (switched off) already has this mobile number.')).toHaveFocus();
    // Nothing is saved yet, and nothing that was typed is lost.
    expect(ravi).toMatchObject({ name: 'Ravi', site_id: NORTH });
    expect(field('Name')).toHaveValue('Ravi Kumar');
    expect(field(SITE)).toHaveValue(EAST);
    expect(field(NUMBER)).toHaveValue('9876500000');
    await user.click(button('Save anyway'));
    await heading('Ravi Kumar');
    const typed = { name: 'Ravi Kumar', site_id: EAST, mobile: '9876500000' };
    const last = { confirm_last_guard: true };
    expect(writes().map(({ body }) => body)).toEqual([
      typed,
      { ...typed, ...last },
      { ...typed, ...last, confirm_duplicate: true },
    ]);
    expect(field(NUMBER)).toHaveValue('');
  });

  it('an answer counts only for what was asked', async () => {
    sunita.active = false;
    const { user } = await openGuard();
    await type(user, NUMBER, '9876500000');
    await chooseEast(user);
    await user.click(button('Move anyway'));
    await text(/^Sunita/);
    await type(user, NUMBER, '9812345679');
    noButton('Save anyway');
    await user.click(button('Save changes'));
    expect(screen.getByText(`${MOVE} ${LAST}`)).toBeVisible();
    expect(writes()).toHaveLength(1);
  });

  it('says so if the new site was closed meanwhile', async () => {
    const { user } = await openGuard();
    api.admin.choices.sites[2].active = false;
    await chooseEast(user);
    await user.click(button('Yes, move'));
    await alertText('This site is not available. Choose another site.');
    gone('Saved.');
    expect(field(SITE)).toHaveValue(EAST);
  });

  it('of somebody who is switched off needs no warning', async () => {
    ravi.active = false;
    const { user } = await openGuard();
    await chooseEast(user);
    await text('Saved.');
    expect(lastWrite().body).toEqual({ site_id: EAST });
  });

  it('keeps a site that is no longer active, and can be edited all the same', async () => {
    ravi.site_id = SOUTH;
    const { user } = await openGuard();
    expect(optionsOf(SITE)).toContain('South plant (no longer active)');
    await type(user, 'Name', 'Ravi Kumar');
    await user.click(button('Save changes'));
    await text('Saved.');
    expect(lastWrite().body).toEqual({ name: 'Ravi Kumar' });
  });
});

describe('switching off and on', () => {
  it('asks first, both ways', async () => {
    const { user } = await openGuard();
    await user.click(button('Switch off'));
    expect(screen.getByText(OFF)).toHaveFocus();
    await user.click(button('Cancel'));
    gone(OFF);
    expect(writes()).toEqual([]);
    await user.click(button('Switch off'));
    await user.click(button('Yes, switch off'));
    expect(await text('Switched off')).toBeVisible();
    expect(lastWrite()).toMatchObject({ path: `${ONE}/disable`, method: 'POST', body: undefined });
    // No codes for somebody who cannot sign in.
    expect(screen.getByText('Switch the guard on first.')).toBeVisible();
    noButton('Reset PIN');

    await user.click(button('Switch on'));
    await text('Switch on Ravi? They can sign in again with the PIN they had.');
    await user.click(button('Yes, switch on'));
    expect(await text('Active')).toBeVisible();
    expect(lastWrite()).toMatchObject({ path: `${ONE}/enable`, method: 'POST' });
    expect(writes()).toHaveLength(2);
  });

  it('warns about the last active guard before the first try', async () => {
    sunita.active = false;
    const { user } = await openGuard();
    await user.click(button('Switch off'));
    expect(screen.getByText(`${OFF} ${LAST}`)).toHaveFocus();
    await user.click(button('Switch off anyway'));
    await text('Switched off');
    expect(writes()).toHaveLength(1);
    expect(lastWrite().body).toEqual({ confirm_last_guard: true });
  });

  it('asks again if the server says so', async () => {
    const { user } = await openGuard();
    sunita.active = false;
    await user.click(button('Switch off'));
    await user.click(button('Yes, switch off'));
    expect(await text(`${OFF} ${LAST}`)).toHaveFocus();
    expect(ravi.active).toBe(true);
    await user.click(button('Switch off anyway'));
    await text('Switched off');
    expect(lastWrite().body).toEqual({ confirm_last_guard: true });
  });
});

describe('codes that are shown once', () => {
  it.each([
    ['Reset PIN', 'Yes, reset PIN', '/reset-pin', /The guard chooses a new PIN/],
    ['Backup code', 'Yes, make a code', '/backup-code', /It works once, within 1 hour/],
  ])('%s asks first, shows it, and forgets it on leaving', async (name, yes, way, note) => {
    ravi.locked_until = '2026-12-28T04:40:00Z';
    const { user, state, address } = await openGuard();
    await user.click(button(name));
    await user.click(button('Cancel'));
    expect(writes()).toEqual([]);
    await user.click(button(name));
    api.failNext(ONE + way, networkFailure);
    await user.click(button(yes));
    await alertText(/No network/);
    await user.click(button(yes));
    expect(await text(note)).toBeVisible();
    const [code] = api.admin.codesMade;
    expect(screen.getByText(code)).toBeVisible();
    expect(lastWrite()).toMatchObject({ path: ONE + way, method: 'POST', body: undefined });
    expect(address()).toBe(PAGE);
    expect(state()).toBeNull();
    noButton(yes);

    await user.click(screen.getByRole('link', { name: 'Back to the guards' }));
    await user.click(await screen.findByRole('link', { name: 'Ravi' }));
    await heading('Ravi');
    gone(code);
    expect(writes()).toHaveLength(2);
  });

  it('a backup code does not hide the PIN, and is gone once the guard is off', async () => {
    const { user } = await openGuard();
    await user.click(button('Reset PIN'));
    await user.click(button('Yes, reset PIN'));
    await press(user, 'Backup code');
    await user.click(button('Yes, make a code'));
    const backup = await text(/^K7M2-9QXD/);
    const [pin] = api.admin.codesMade;
    expect(screen.getByText(pin)).toBeVisible();
    expect(backup).toBeVisible();
    await press(user, 'Switch off');
    await user.click(button('Yes, switch off'));
    await text('Switched off');
    gone(/^K7M2-9QXD/);
    // Still the PIN for when they are switched on again.
    expect(screen.getByText(pin)).toBeVisible();
  });

  it('another guard’s page does not show it, nor does signing in again', async () => {
    const { user } = await openGuard();
    await user.click(button('Reset PIN'));
    await user.click(button('Yes, reset PIN'));
    await text('Temporary PIN');
    await waitFor(() => expect(field(NUMBER)).toBeEnabled());
    await type(user, NUMBER, '9876500000');
    await user.click(button('Replace number'));
    await user.click(await screen.findByRole('link', { name: 'Open that guard' }));
    await heading('Sunita');
    gone('Temporary PIN');
    expect(field(NUMBER)).toHaveValue('');
    await user.click(button('Sign out'));
    await heading('Admin sign-in');
    expect(document.body.innerHTML).not.toContain(api.admin.codesMade[0]);
  });
});

it('keeps names, mobiles and codes out of addresses, storage and the console', async () => {
  const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
    vi.spyOn(console, name).mockImplementation(() => {}),
  );
  const seen = [];
  const { user, address, state } = openAdmin(LIST);
  const look = () => seen.push(address(), JSON.stringify(state()));
  await heading('Guards');
  await user.type(field('Search'), 'Sunita');
  await user.click(button('Show guards'));
  await waitFor(() => expect(api.bodies(`${USERS}/search`).at(-1).search).toBe('Sunita'));
  look();
  await user.click(screen.getByRole('link', { name: 'Add guard' }));
  await heading('Add guard');
  await type(user, 'User code', 'asif');
  await type(user, 'Name', 'Asif Khan');
  await type(user, 'Mobile', '9876500000');
  await pick(user, SITE, 'North plant');
  await user.click(button('Save guard'));
  await text(IN_USE);
  look();
  await user.click(button('Save anyway'));
  await heading('Asif Khan');
  look();
  await user.click(button('Backup code'));
  await user.click(button('Yes, make a code'));
  await text(/^K7M2-9QXD/);
  await waitFor(() => expect(field(NUMBER)).toBeEnabled());
  await type(user, NUMBER, '9812366666');
  await user.click(button('Replace number'));
  await text('••••6666');
  look();

  const places = [
    ...seen,
    window.location.href,
    JSON.stringify(window.history.state),
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    ...api.calls.map((call) => call.url),
    JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
  ];
  expect(api.admin.codesMade).toHaveLength(2);
  for (const place of places) {
    for (const secret of ['98765', '98123', 'Sunita', 'Asif', ...api.admin.codesMade]) {
      expect(place ?? '').not.toContain(secret);
    }
  }
  expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);
});

import { screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { fakeHost, NORTH, SOUTH } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';
import { alertText, noButton } from '../../test/guard.jsx';

const ADD = '/admin/hosts';
const ONE = '/admin/hosts/host-1';
const BAD_MOBILE = 'This mobile number is not correct. Check it and try again.';
const CLOSED_SITE = 'This site is not available. Choose another site.';

let api;
beforeEach(() => {
  // 10 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T04:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
});
afterEach(() => vi.useRealTimers());

const writes = () => api.calls.filter(({ method, path }) => method !== 'GET' && isHost(path));
const isHost = (path) => path.startsWith('/admin/hosts') && path !== '/admin/hosts/search';
const lastBody = () => writes().at(-1).body;
const field = (label) => screen.getByLabelText(label);
const text = (value) => screen.findByText(value);
const pick = (user, label, name) => user.selectOptions(field(label), name);
const optionsOf = (label) => [...field(label).options].map((option) => option.textContent);

async function type(user, label, value) {
  await user.clear(field(label));
  if (value) await user.type(field(label), value);
}

describe('adding a host', () => {
  async function openForm(path = ADD + '/new') {
    const view = openAdmin(path);
    await heading('Add host');
    return view;
  }

  async function fill(user, { name = 'Chitra Iyer', mobile = '98123 45679', site = 'All sites' }) {
    await type(user, 'Name', name);
    await type(user, 'Mobile', mobile);
    if (site) await pick(user, 'Host’s site', site);
  }

  it('sends one request with the button, and opens the new host', async () => {
    const { user, address, back } = openAdmin('/admin/hosts?state=off');
    await heading('Hosts');
    await user.click(screen.getByRole('link', { name: 'Add host' }));
    await heading('Add host');
    await fill(user, { name: ' Chitra Iyer ', site: 'North plant' });
    await type(user, 'Email', 'chitra@example.com');
    await type(user, 'Department', 'Stores');
    expect(writes()).toEqual([]);
    await user.click(button('Save host'));
    await heading('Chitra Iyer');
    expect(await text('Host added.')).toBeVisible();
    expect(writes()).toHaveLength(1);
    expect(writes()[0]).toMatchObject({ path: ADD, method: 'POST' });
    expect(lastBody()).toEqual({
      name: 'Chitra Iyer',
      mobile: '98123 45679',
      email: 'chitra@example.com',
      department: 'Stores',
      site_id: NORTH,
    });
    expect(address()).toBe('/admin/hosts/host-new-3?state=off');
    expect(await text('••••5679')).toBeVisible();
    // Back is the list, not the filled form, and the list is asked for again.
    const lists = api.count('/admin/hosts/search');
    back();
    await heading('Hosts');
    await waitFor(() => expect(api.count('/admin/hosts/search')).toBe(lists + 1));
  });

  it('needs a site, and "All sites" is a choice of its own', async () => {
    const { user } = await openForm();
    expect(field('Host’s site')).toHaveValue('');
    expect(optionsOf('Host’s site')).toEqual(['Choose a site', 'All sites', 'North plant']);
    await fill(user, { site: null });
    await user.click(button('Save host'));
    expect(writes()).toEqual([]);
    await pick(user, 'Host’s site', 'All sites');
    await user.click(button('Save host'));
    await heading('Chitra Iyer');
    expect(lastBody()).toMatchObject({ site_id: null, email: null, department: null });
  });

  it('starts at the site of the filter, unless that is no longer active', async () => {
    const { user, unmount } = await openForm(`${ADD}/new?site=${NORTH}`);
    expect(field('Host’s site')).toHaveValue(NORTH);
    // Another site in the filter changes nothing that was typed or chosen.
    await type(user, 'Name', 'Chitra');
    await pick(user, 'Site', 'All sites');
    expect(field('Name')).toHaveValue('Chitra');
    expect(field('Host’s site')).toHaveValue(NORTH);
    unmount();
    await openForm(`${ADD}/new?site=${SOUTH}`);
    expect(field('Host’s site')).toHaveValue('');
  });

  it('needs a name and a mobile', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '' });
    await user.click(button('Save host'));
    await fill(user, { name: '' });
    await user.click(button('Save host'));
    expect(writes()).toEqual([]);
  });

  it('a mobile in use is a question, and "Save anyway" sends the same again', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '9812340000' });
    await user.click(button('Save host'));
    const question = await text('Ashok Jain (switched off) already has this mobile number.');
    expect(question).toHaveFocus();
    expect(screen.getByRole('link', { name: 'Open that host' })).toHaveAttribute(
      'href',
      '/admin/hosts/host-2',
    );
    noButton('Save host');
    expect(writes()).toHaveLength(1);
    const first = lastBody();
    await user.click(button('Save anyway'));
    await heading('Chitra Iyer');
    expect(writes()).toHaveLength(2);
    expect(lastBody()).toEqual({ ...first, confirm_duplicate: true });
  });

  it('Cancel or any edit takes the question away, and the next save asks again', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '9812345678' });
    await user.click(button('Save host'));
    await text('Asha Rao already has this mobile number.');
    await user.click(button('Cancel'));
    noButton('Save anyway');
    expect(field('Mobile')).toHaveValue('9812345678');
    await user.click(button('Save host'));
    await text('Asha Rao already has this mobile number.');
    await user.type(field('Department'), 'S');
    noButton('Save anyway');
    expect(writes()).toHaveLength(2);
    for (const { body } of writes()) expect(body).not.toHaveProperty('confirm_duplicate');
  });

  it('shows errors in words, keeps the form, and never repeats the number', async () => {
    const { user } = await openForm();
    await fill(user, { mobile: '12345', site: 'North plant' });
    await user.click(button('Save host'));
    await alertText(BAD_MOBILE);
    expect(screen.getByRole('alert')).not.toHaveTextContent('12345');

    await type(user, 'Mobile', '9812345679');
    // Closed after this tab was opened.
    api.admin.choices.sites[0].active = false;
    await user.click(button('Save host'));
    await alertText(CLOSED_SITE);
    api.admin.choices.sites[0].active = true;
    api.failNext(ADD, () => problem(422, 'country_code_not_allowed'));
    await user.click(button('Save host'));
    await alertText('Numbers from this country are not accepted here.');
    api.failNext(ADD, networkFailure);
    await user.click(button('Save host'));
    await alertText(/No network/);
    expect(field('Name')).toHaveValue('Chitra Iyer');
    await user.click(button('Save host'));
    await heading('Chitra Iyer');
  });
});

describe('an open host', () => {
  async function openHost(path = ONE) {
    const view = openAdmin(path);
    await heading('Asha Rao');
    return view;
  }

  it('is read once, and shows the end of the mobile only', async () => {
    const { container } = await openHost();
    expect(api.count(ONE)).toBe(1);
    expect(screen.getByText('••••5678')).toBeVisible();
    expect(field('New mobile number')).toHaveValue('');
    expect(field('New mobile number')).toHaveAttribute('autocomplete', 'off');
    expect(field('Email')).toHaveValue('asha@example.com');
    expect(container.innerHTML).not.toContain('98123');
    expect(writes()).toEqual([]);
  });

  it('sends only the changed fields', async () => {
    const { user } = await openHost();
    expect(button('Save changes')).toBeDisabled();
    await type(user, 'Name', 'Asha Patil');
    await type(user, 'Name', 'Asha Rao');
    // The same as before is no change.
    expect(button('Save changes')).toBeDisabled();
    await type(user, 'Department', '');
    await pick(user, 'Host’s site', 'North plant');
    expect(writes()).toEqual([]);
    await user.click(button('Save changes'));
    expect(await text('Saved.')).toBeVisible();
    expect(writes()[0]).toMatchObject({ path: ONE, method: 'PATCH' });
    expect(lastBody()).toEqual({ department: null, site_id: NORTH });
    await waitFor(() => expect(button('Save changes')).toBeDisabled());
    expect(field('Host’s site')).toHaveValue(NORTH);

    await pick(user, 'Host’s site', 'All sites');
    await user.click(button('Save changes'));
    await waitFor(() => expect(writes()).toHaveLength(2));
    expect(lastBody()).toEqual({ site_id: null });
  });

  it('a new number is typed in full and sent alone, and the field is emptied', async () => {
    const { user } = await openHost();
    await user.click(button('Replace number'));
    expect(writes()).toEqual([]);
    await type(user, 'Name', 'Asha Patil');
    await type(user, 'New mobile number', '98123 45679');
    await user.click(button('Replace number'));
    expect(await text('••••5679')).toBeVisible();
    expect(lastBody()).toEqual({ mobile: '98123 45679' });
    expect(field('New mobile number')).toHaveValue('');
    // What was typed elsewhere is still there, and not saved.
    expect(field('Name')).toHaveValue('Asha Patil');
    expect(button('Save changes')).toBeEnabled();
  });

  it('asks before it saves a number that is in use', async () => {
    const { user } = await openHost();
    await type(user, 'New mobile number', '9812340000');
    await user.click(button('Replace number'));
    await text('Ashok Jain (switched off) already has this mobile number.');
    await user.type(field('New mobile number'), '1');
    noButton('Save anyway');
    await type(user, 'New mobile number', '9812340000');
    await user.click(button('Replace number'));
    await user.click(await screen.findByRole('button', { name: 'Save anyway' }));
    expect(await text('••••0000')).toBeVisible();
    expect(lastBody()).toEqual({ mobile: '9812340000', confirm_duplicate: true });
    noButton('Save anyway');
  });

  it('a wrong number has the text for hosts, not the one of the register', async () => {
    const { user } = await openHost();
    await type(user, 'New mobile number', '12345');
    await user.click(button('Replace number'));
    await alertText(BAD_MOBILE);
    expect(screen.getByRole('alert')).not.toHaveTextContent('12345');
    expect(field('New mobile number')).toHaveValue('12345');
  });

  it('switches off and on only after a yes', async () => {
    const { user } = await openHost();
    const OFF =
      'Switch off Asha Rao? Guards can no longer choose this host, and links already sent stop working.';
    await user.click(button('Switch off'));
    expect(screen.getByText(OFF)).toHaveFocus();
    await user.click(button('Cancel'));
    expect(screen.queryByText(OFF)).toBeNull();
    expect(writes()).toEqual([]);

    await user.click(button('Switch off'));
    await user.click(button('Yes, switch off'));
    expect(await text('Switched off')).toBeVisible();
    expect(lastBody()).toEqual({ active: false });
    await user.click(button('Switch on'));
    expect(
      screen.getByText(
        'Switch on Asha Rao? Guards can choose this host again. Old links stay closed.',
      ),
    ).toBeVisible();
    expect(writes()).toHaveLength(1);
    await user.click(button('Yes, switch on'));
    expect(await text('Active')).toBeVisible();
    expect(lastBody()).toEqual({ active: true });
  });

  it('keeps a site that is no longer active, and can be edited all the same', async () => {
    api.admin.hosts[0].site_id = SOUTH;
    const { user } = await openHost();
    expect(field('Host’s site')).toHaveValue(SOUTH);
    expect(optionsOf('Host’s site')).toContain('South plant (no longer active)');
    await type(user, 'Department', 'Canteen');
    await user.click(button('Save changes'));
    await text('Saved.');
    expect(lastBody()).toEqual({ department: 'Canteen' });
  });

  it('says so if the chosen site was closed meanwhile', async () => {
    const { user } = await openHost();
    api.admin.choices.sites[0].active = false;
    await pick(user, 'Host’s site', 'North plant');
    await user.click(button('Save changes'));
    await alertText(CLOSED_SITE);
    expect(screen.queryByText('Saved.')).toBeNull();
  });

  it('another site in the filter goes back to the list', async () => {
    const { user, address } = await openHost(`${ONE}?state=active`);
    await pick(user, 'Site', 'North plant');
    await heading('Hosts');
    expect(address()).toBe(`/admin/hosts?state=active&site=${NORTH}`);
  });

  it('says when there is no such host, and can try again after a fault', async () => {
    const { unmount } = openAdmin('/admin/hosts/nobody');
    await alertText('This host could not be found.');
    noButton('Try again');
    unmount();
    api.failNext(ONE, networkFailure);
    const { user } = openAdmin(ONE);
    await alertText(/No network/);
    await user.click(button('Try again'));
    await heading('Asha Rao');
  });

  it('a session that is over leads to the sign-in', async () => {
    const { user } = await openHost();
    api.admin.session = null;
    await user.click(button('Switch off'));
    await user.click(button('Yes, switch off'));
    await heading('Admin sign-in');
    expect(api.admin.hosts[0].active).toBe(true);
  });
});

it('keeps mobiles and names out of addresses, storage and the console', async () => {
  const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
    vi.spyOn(console, name).mockImplementation(() => {}),
  );
  const seen = [];
  api.admin.hosts.push(fakeHost('host-3', { name: 'Zoya Khan', mobile: '+919812355555' }));
  const { user, address } = openAdmin('/admin/hosts');
  await heading('Hosts');
  await user.type(field('Search'), 'Zoya');
  await user.click(button('Show hosts'));
  await waitFor(() => expect(api.bodies('/admin/hosts/search').at(-1).search).toBe('Zoya'));
  seen.push(address());
  await user.click(screen.getByRole('link', { name: 'Add host' }));
  await heading('Add host');
  await type(user, 'Name', 'Chitra Iyer');
  await type(user, 'Mobile', '9812355555');
  await pick(user, 'Host’s site', 'All sites');
  await user.click(button('Save host'));
  await text('Zoya Khan already has this mobile number.');
  seen.push(address());
  await user.click(button('Save anyway'));
  await heading('Chitra Iyer');
  await type(user, 'New mobile number', '9812366666');
  await user.click(button('Replace number'));
  await text('••••6666');

  const places = [
    ...seen,
    address(),
    window.location.href,
    JSON.stringify(window.history.state),
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    ...api.calls.map((call) => call.url),
    JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
  ];
  for (const place of places) {
    for (const secret of ['98123', 'Zoya', 'Chitra']) expect(place ?? '').not.toContain(secret);
  }
  expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);
});

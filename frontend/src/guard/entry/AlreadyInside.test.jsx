import { screen, within } from '@testing-library/react';
import { beforeEach, expect, it } from 'vitest';

import { button, heading, openApp } from '../../test/app.jsx';
import { cameraFile, installFakeCamera } from '../../test/camera.js';
import { installFakeApi, openVisit, problem, SHIFT } from '../../test/fakeApi.js';
import { alertInBoth, keysOf, noButton } from '../../test/guard.jsx';

const MOBILE = '9876501234';
const INSIDE = { visit_id: 'v1', since: '2026-12-23T07:15:00Z', gate_name: 'Back gate' };

let api;
beforeEach(() => {
  api = installFakeApi();
  installFakeCamera();
  api.resume();
  api.shift = SHIFT;
  api.inside = [openVisit('v1')];
});

async function start() {
  const { user, container } = openApp();
  await user.click(await screen.findByRole('button', { name: 'New visitor' }));
  await user.type(await screen.findByLabelText('Mobile number'), MOBILE);
  await user.click(button('Continue'));
  return { user, container };
}

async function takePhoto(user, container) {
  await heading('Visitor’s photo');
  await user.click(screen.getByRole('checkbox'));
  await user.upload(container.querySelector('input[type="file"]'), cameraFile());
  await user.click(await screen.findByRole('button', { name: 'Use this photo' }));
}

/** An entry that the server refuses, because the lookup did not know. */
async function refusedEntry() {
  const { user, container } = await start();
  await takePhoto(user, container);
  await user.type(await screen.findByLabelText('Name'), 'meera nair');
  await user.selectOptions(screen.getByLabelText('Visitor type'), 'Vendor');
  await user.type(screen.getByLabelText('Purpose of visit'), 'Service');
  await user.click(button('Check in'));
  return { user, container };
}

/** Through the check-out that "Already inside" opened. */
async function checkOut(user) {
  await heading('Check out a visitor');
  expect(screen.getByLabelText('Mobile number')).toHaveValue(MOBILE);
  await user.click(button('Continue'));
  await heading('Is this the visitor?');
  await user.click(button('Check out'));
  await screen.findByText('Checked out');
}

it('the picker says who is inside, and only the others can be picked', async () => {
  api.visitors = [
    { id: 'p1', name: 'Meera Nair', company: 'Nair Tools', inside: INSIDE },
    { id: 'p2', name: 'Anil Nair', company: null, inside: null },
  ];
  const { user } = await start();
  await heading('Who is it?');
  const [meera, anil] = screen.getAllByRole('listitem');
  expect(meera).toHaveTextContent(/Already inside since 23 Dec.* at Back gate/);
  expect(within(meera).getAllByRole('button')).toHaveLength(1);
  expect(within(anil).getByRole('button', { name: 'Anil Nair' })).toBeVisible();
  await user.click(button('हिन्दी'));
  expect(meera).toHaveTextContent(/से अंदर हैं, एंट्री गेट: Back gate/);
  await user.click(button('English'));

  // Nothing is looked up until the guard taps Continue.
  await user.click(button('Check out: Meera Nair'));
  await heading('Check out a visitor');
  expect(api.count('/checkout/lookup')).toBe(0);
  await checkOut(user);

  // Now she can come in again, with the picker as it was.
  await user.click(button('Continue the check-in'));
  await heading('Who is it?');
  await user.click(button('Meera Nair Nair Tools'));
  await heading('Visitor’s photo');
});

it('a refused check-in says since when, and goes on after the check-out', async () => {
  const { user } = await refusedEntry();
  await heading('Already inside');
  expect(screen.getByText(/Already inside since 23 Dec.* at Back gate/)).toBeVisible();
  expect(screen.getByRole('alert')).toBeEmptyDOMElement();
  noButton('Check in');
  await user.click(button('Check out'));
  await checkOut(user);

  await user.click(button('Continue the check-in'));
  await heading('Visitor’s details');
  expect(screen.getByLabelText('Name')).toHaveValue('meera nair');
  expect(screen.getByLabelText('Purpose of visit')).toHaveValue('Service');
  await user.click(button('Check in'));
  await heading('Visitor pass');
  expect(new Set(keysOf(api, '/visits')).size).toBe(1);
  expect(api.count('/photos')).toBe(1);
});

it('without details it still says so and offers the check-out', async () => {
  api.failNext('/visits', () => problem(409, 'already_checked_in'));
  const { user } = await refusedEntry();
  await heading('Already inside');
  await alertInBoth(user, 'already_checked_in');
  expect(screen.queryByText(/Already inside since/)).toBeNull();
  await user.click(button('Check out'));
  await heading('Check out a visitor');
});

it('Back returns to the entry, before and after the check-out screen', async () => {
  const { user } = await refusedEntry();
  await heading('Already inside');
  await user.click(button('Check out'));
  await heading('Check out a visitor');
  await user.click(button('Back'));
  await heading('Already inside');
  await user.click(button('Back'));
  await heading('Visitor’s details');
  expect(screen.getByLabelText('Name')).toHaveValue('meera nair');
});

it('goes on with the entry when someone else closed the visit first', async () => {
  const { user } = await refusedEntry();
  await user.click(await screen.findByRole('button', { name: 'Check out' }));
  api.inside = [];
  await user.click(await screen.findByRole('button', { name: 'Continue' }));
  await alertInBoth(user, 'no_open_visit');
  await user.click(button('Back'));
  await heading('Visitor’s details');
  await user.click(button('Check in'));
  await heading('Visitor pass');
});

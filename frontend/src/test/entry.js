import { screen } from '@testing-library/react';

import { button, heading, openApp } from './app.jsx';
import { cameraFile } from './camera.js';

export const HOSTS = [
  { id: 'host-2', name: 'Anil Shah', department: null },
  { id: 'host-1', name: 'Asha Rao', department: 'Stores' },
];

/** From Home to a complete form, with the OTP off. */
export async function toDetails() {
  const { user, container } = openApp();
  await user.click(await screen.findByRole('button', { name: 'New visitor' }));
  await user.type(await screen.findByLabelText('Mobile number'), '9876501234');
  await user.click(button('Continue'));
  await heading('Visitor’s photo');
  await user.click(screen.getByRole('checkbox', { name: 'The visitor agrees' }));
  await user.upload(container.querySelector('input[type="file"]'), cameraFile());
  await user.click(await screen.findByRole('button', { name: 'Use this photo' }));
  await heading('Visitor’s details');
  await user.type(screen.getByLabelText('Name'), 'Meera Nair');
  await user.selectOptions(screen.getByLabelText('Visitor type'), 'Vendor');
  await user.type(screen.getByLabelText('Purpose of visit'), 'Service');
  return { user, container };
}

export async function pickHost(user, name = 'Asha Rao Stores') {
  await user.click(screen.getByRole('button', { name: /^Host: / }));
  await user.click(await screen.findByRole('button', { name }));
  await heading('Visitor’s details');
}

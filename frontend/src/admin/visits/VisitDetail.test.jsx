import { screen, waitFor, within } from '@testing-library/react';
import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { beforeEach, describe, expect, it } from 'vitest';

import texts from '../../i18n/admin.en.js';
import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { installFakeCamera } from '../../test/camera.js';
import { adminVisit } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure } from '../../test/fakeApi.js';

const PATH = '/admin/visits/visit-1';

let api;
beforeEach(() => {
  api = installFakeApi();
  api.admin.resume();
});

async function openVisit(changes, query = '') {
  api.admin.visits = [adminVisit('visit-1', changes)];
  const view = openAdmin(PATH + query);
  await heading('Meera Nair');
  return view;
}

/** The value beside a label, inside the part of the page with this title. */
function fact(section, label) {
  const part = screen.getByRole('heading', { name: section }).closest('section');
  return within(part).queryByText(label, { selector: 'dt' })?.nextElementSibling.textContent;
}
const events = () =>
  within(screen.getByRole('heading', { name: 'Timeline' }).closest('section'))
    .getAllByRole('listitem')
    .map((item) => item.textContent);

describe('one visit', () => {
  it('shows the full mobile at once, and is asked for only once', async () => {
    await openVisit({ id_type: 'pan', id_last4: '391K' });
    expect(fact('Visitor', 'Mobile')).toBe('+919876501234');
    expect(fact('Visitor', 'ID')).toBe('PAN, last 4: 391K');
    expect(fact('Entry', 'Guard')).toBe('Ravi');
    expect(fact('Entry', 'Check-in')).toMatch(/28 Dec 2026,? 10:00 am/i);
    expect(fact('Entry', 'OTP')).toBe('Not required');
    expect(fact('Exit', 'Status')).toBe('Inside');
    for (const label of ['Check-out', 'Time inside', 'Guard', 'OTP', 'Why forced out']) {
      expect(fact('Exit', label), label).toBeUndefined();
    }
    expect(screen.queryByRole('heading', { name: 'Host’s answer' })).toBeNull();
    // Every request is an audit event, also under React's double mount.
    expect(api.admin.looks).toEqual(['visit visit-1']);
    // Opened by its address, so the register was not needed.
    expect(api.count('/admin/visits/search')).toBe(0);
  });

  it('shows the exit, with overrides at both ends', async () => {
    const overridden = {
      status: 'overridden',
      verified_at: '2026-12-28T04:28:00Z',
      override_reason: 'sms_not_received',
      override_note: 'Tried twice',
    };
    await openVisit({
      status: 'left',
      check_out_at: '2026-12-28T06:35:30Z',
      exit_guard: 'Sunil',
      exit_gate_name: 'Back gate',
      otp_entry: overridden,
      otp_exit: { ...overridden, override_reason: 'other', override_note: 'Phone lost' },
    });
    expect(fact('Exit', 'Time inside')).toBe('2 h 5 min');
    expect(fact('Exit', 'Exit gate')).toBe('Back gate');
    expect(fact('Exit', 'Guard')).toBe('Sunil');
    expect(fact('Entry', 'OTP')).toBe('Continued without OTP');
    expect(fact('Entry', 'Why without OTP')).toBe('The SMS did not arrive');
    expect(fact('Entry', 'Note on the OTP')).toBe('Tried twice');
    expect(fact('Exit', 'Note on the OTP')).toBe('Phone lost');
  });

  it('shows why a visitor was forced out, and no time inside', async () => {
    await openVisit({
      status: 'forced_out',
      check_out_at: '2026-12-28T12:00:00Z',
      force_out_reason: 'left_unseen',
      force_out_note: 'Shift change',
      exit_guard: 'Sunil',
    });
    expect(fact('Exit', 'Status')).toBe('Forced out');
    expect(fact('Exit', 'Why forced out')).toBe('Left without checking out');
    expect(fact('Exit', 'Note on the force-out')).toBe('Shift change');
    expect(fact('Exit', 'Time inside')).toBeUndefined();
    expect(fact('Exit', 'Guard')).toBe('Sunil');
    expect(fact('Exit', 'Closed by admin')).toBeUndefined();
  });

  it('names an admin who closed the visit, but not as a guard', async () => {
    await openVisit({
      status: 'forced_out',
      check_out_at: '2026-12-28T12:00:00Z',
      force_out_reason: 'other',
      closed_by_admin: true,
      closing_admin: 'Boss',
    });
    expect(fact('Exit', 'Closed by admin')).toBe('Boss');
    expect(fact('Exit', 'Guard')).toBeUndefined();
  });

  it('shows the host’s answer and every link', async () => {
    const link = { sent_by: 'Ravi', used_at: null, replaced_at: null };
    await openVisit({
      host_name: 'Asha Rao',
      approval_state: 'approved_from',
      approval: {
        state: 'approved_from',
        host_name: 'Asha Rao',
        requested_at: '2026-12-28T04:30:00Z',
        expires_at: '2026-12-28T05:00:00Z',
        decided_at: '2026-12-28T04:40:00Z',
        approve_from: '2026-12-28T05:30:00Z',
        note: 'In a meeting',
        links: [
          {
            ...link,
            sent_at: '2026-12-28T04:30:00Z',
            sms_status: 'failed',
            replaced_at: '2026-12-28T04:35:00Z',
          },
          {
            ...link,
            sent_at: '2026-12-28T04:35:00Z',
            sms_status: 'sent',
            used_at: '2026-12-28T04:40:00Z',
          },
        ],
      },
    });
    const answer = 'Host’s answer';
    expect(fact(answer, 'Host')).toBe('Asha Rao');
    expect(fact(answer, answer)).toMatch(/^Approved, wait until 28 Dec 2026,? 11:00 am$/i);
    expect(fact(answer, 'Host’s note')).toBe('In a meeting');
    const links = within(screen.getByRole('heading', { name: answer }).closest('section'));
    const [first, second] = links.getAllByRole('listitem').map((item) => item.textContent);
    expect(first).toMatch(/SMS could not be sent.*Replaced 28 Dec 2026,? 10:05 am/i);
    expect(second).toMatch(/SMS sent.*Used 28 Dec 2026,? 10:10 am/i);
  });

  it('goes back to the same filters', async () => {
    const { user, address } = await openVisit({}, '?status=inside');
    await user.click(screen.getByRole('link', { name: 'Back to the visits' }));
    await heading('Visits');
    expect(address()).toBe('/admin/visits?status=inside');
  });

  it('says when there is no such visit', async () => {
    openAdmin(PATH);
    expect(await screen.findByText('This visit was not found.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
  });

  it('can be tried again without a network', async () => {
    api.admin.visits = [adminVisit('visit-1')];
    api.failNext(PATH, networkFailure);
    const { user } = openAdmin(PATH);
    expect(await screen.findByText(/No network/)).toBeVisible();
    await user.click(button('Try again'));
    await heading('Meera Nair');
  });
});

describe('photos', () => {
  it('load only when asked for, and are dropped when the visit closes', async () => {
    const { urls } = installFakeCamera();
    const { user } = await openVisit({ has_exit_photo: true });
    expect(api.admin.looks).toEqual(['visit visit-1']);
    await user.click(button('Show entry photo'));
    expect(await screen.findByRole('img', { name: 'Photo of the visitor' })).toBeVisible();
    expect(api.admin.looks).toEqual(['visit visit-1', 'entry visit-1']);
    await user.click(button('Show exit photo'));
    await waitFor(() => expect(screen.getAllByRole('img')).toHaveLength(2));
    expect(api.admin.looks.at(-1)).toBe('exit visit-1');
    expect(urls.size).toBe(2);
    await user.click(screen.getByRole('link', { name: 'Back to the visits' }));
    await heading('Visits');
    expect(urls.size).toBe(0);
  });

  it('has no button for an exit photo that does not exist', async () => {
    await openVisit();
    expect(screen.queryByRole('button', { name: 'Show exit photo' })).toBeNull();
  });

  it('a failure stays beside the photo and can be tried again', async () => {
    installFakeCamera();
    const { user } = await openVisit();
    api.failNext(`${PATH}/photo/entry`, networkFailure);
    await user.click(button('Show entry photo'));
    expect(await screen.findByText(/No network/)).toBeVisible();
    expect(fact('Visitor', 'Mobile')).toBe('+919876501234');
    await user.click(button('Show entry photo'));
    expect(await screen.findByRole('img')).toBeVisible();
    expect(screen.queryByText(/No network/)).toBeNull();
  });
});

describe('the timeline', () => {
  const event = (seq, action, changes = {}) => ({
    seq,
    occurred_at: '2026-12-28T04:30:00Z',
    actor_type: 'admin',
    actor_name: 'Boss',
    action,
    payload: {},
    ...changes,
  });

  it('says what happened, when and by whom', async () => {
    await openVisit({
      timeline: [
        event(1, 'visit.checked_in', { actor_type: 'guard', actor_name: 'Ravi' }),
        event(2, 'approval.expired', { actor_type: 'system', actor_name: null }),
        event(3, 'photo.viewed', { payload: { photo: 'exit' } }),
        event(4, 'photo.viewed', { actor_type: 'guard', actor_name: 'Ravi' }),
        event(5, 'visit.invented'),
      ],
    });
    const found = events();
    expect(found[0]).toMatch(/^Checked in28 Dec 2026,? 10:00 am · Ravi \(guard\)$/i);
    expect(found[1]).toMatch(/^The host did not answer in time.*· system$/);
    expect(found[2]).toMatch(/^Exit photo viewed.*Boss \(admin\)$/);
    expect(found[3]).toMatch(/^Photo viewed/);
    expect(found[4]).toMatch(/^visit\.invented/);
    expect(screen.queryByText(/latest 20 views/)).toBeNull();
  });

  it('says when older views are left out', async () => {
    await openVisit({ timeline: Array.from({ length: 20 }, (_, i) => event(i, 'visit.viewed')) });
    expect(screen.getByText('Only the latest 20 views are listed.')).toBeVisible();
  });

  it('has a text for every event the backend writes about a visit', () => {
    const services = resolve(import.meta.dirname, '../../../../backend/app/services');
    const actions = new Set();
    for (const file of readdirSync(services)) {
      if (!file.endsWith('.py')) continue;
      const source = readFileSync(join(services, file), 'utf8');
      for (const [, action] of source.matchAll(/"((?:visit|approval|photo)\.[a-z_]+)"/g)) {
        actions.add(action);
      }
    }
    expect(actions.size).toBeGreaterThanOrEqual(12);
    for (const action of actions) expect(texts).toHaveProperty([`admin.event.${action}`]);
  });
});

import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { openAdmin } from '../../test/admin.jsx';
import { button, heading } from '../../test/app.jsx';
import { ADMIN_REFRESH_KEY } from '../../test/fakeAdminApi.js';
import { adminVisit } from '../../test/fakeAdminData.js';
import { installFakeApi, networkFailure, problem } from '../../test/fakeApi.js';
import { noButton } from '../../test/guard.jsx';

const PAGE = '/admin/visits/visit-1';
const FORCE = `${PAGE}/force-out`;
const SEARCH = '/admin/visits/search';
const FORCE_OUT = 'Force out';
const REASON = 'Reason';
const NOTE = 'Note: what happened?';
const WENT = 'Went home by the back gate';
const CLOSED = 'This visit is already closed.';

let api;
beforeEach(() => {
  // 11 am in India.
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T05:30:00Z') });
  api = installFakeApi();
  api.admin.resume();
  api.admin.visits = [
    adminVisit('visit-1'),
    adminVisit('visit-2', { visitor_name: 'Karan Shah', mobile: '+919000055555' }),
  ];
});
afterEach(() => vi.useRealTimers());

const field = (label) => screen.getByLabelText(label);
const text = (value) => screen.findByText(value);
const gone = (value) => expect(screen.queryByText(value)).toBeNull();
const sent = () => api.calls.filter((call) => call.path === FORCE);
const keys = () => sent().map((call) => call.headers['Idempotency-Key']);
const looks = () => api.admin.looks.filter((look) => look === 'visit visit-1').length;
const server = () => api.admin.visits[0];

/** The value beside a label under Exit. */
function fact(label) {
  const part = screen.getByRole('heading', { name: 'Exit' }).closest('section');
  return within(part).queryByText(label, { selector: 'dt' })?.nextElementSibling.textContent;
}

async function openVisit(path = PAGE) {
  const view = openAdmin(path);
  await heading('Meera Nair');
  return view;
}

async function openForm(path) {
  const view = await openVisit(path);
  await view.user.click(button(FORCE_OUT));
  return view;
}

async function fill(user, { reason = 'Left without checking out', note = WENT } = {}) {
  await user.selectOptions(field(REASON), reason);
  await user.clear(field(NOTE));
  await user.type(field(NOTE), note);
}

describe('the form', () => {
  it.each([
    ['left', {}],
    ['forced_out', { force_out_reason: 'left_unseen' }],
  ])('has no button for a visit that is %s', async (status, changes) => {
    Object.assign(server(), { status, check_out_at: '2026-12-28T06:00:00Z', ...changes });
    await openVisit();
    noButton(FORCE_OUT);
  });

  it('names the visitor and the time, warns, and sends nothing without a press', async () => {
    const { user } = await openForm();
    const asked = screen.getByText(/^Force out Meera Nair, who checked in on 28 Dec 2026,? 10:00 am\?$/i);
    expect(asked).toHaveFocus();
    expect(
      screen.getByText(
        'There is no undo. A visitor who is really still inside is no longer on the guards’ list.',
      ),
    ).toBeVisible();
    expect([...field(REASON).options].map((option) => option.textContent)).toEqual([
      'Choose a reason',
      'Left without checking out',
      'OTP is not possible',
      'Entered twice by mistake',
      'Other',
    ]);
    await fill(user);
    expect(field(NOTE)).toHaveAccessibleDescription(`${WENT.length} of at most 500 characters.`);
    expect(field(NOTE)).toHaveAttribute('maxlength', '500');
    // A tick, in case something was about to be sent.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(sent()).toEqual([]);
    expect(looks()).toBe(1);
  });

  it('needs a reason and a note', async () => {
    const { user } = await openForm();
    expect(button(FORCE_OUT)).toBeDisabled();
    await user.selectOptions(field(REASON), 'Other');
    expect(button(FORCE_OUT)).toBeDisabled();
    await user.type(field(NOTE), '   ');
    expect(button(FORCE_OUT)).toBeDisabled();
    await user.type(field(NOTE), 'x');
    expect(button(FORCE_OUT)).toBeEnabled();
    await user.selectOptions(field(REASON), 'Choose a reason');
    expect(button(FORCE_OUT)).toBeDisabled();
    expect(sent()).toEqual([]);
  });

  it('Cancel sends nothing and keeps what was typed', async () => {
    const { user } = await openForm();
    await fill(user);
    await user.click(button('Cancel'));
    expect(screen.queryByLabelText(NOTE)).toBeNull();
    await user.click(button(FORCE_OUT));
    expect(field(NOTE)).toHaveValue(WENT);
    expect(field(REASON)).toHaveValue('left_unseen');
    expect(sent()).toEqual([]);
  });
});

describe('closing the visit', () => {
  it('sends one request, then shows who closed it and why', async () => {
    const { user } = await openForm();
    await fill(user, { reason: 'Other', note: ` ${WENT} ` });
    await user.dblClick(button(FORCE_OUT));
    await text('The visit is closed.');
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(sent()).toHaveLength(1);
    expect(sent()[0]).toMatchObject({
      method: 'POST',
      body: { reason_code: 'other', note: WENT },
    });
    expect(keys()[0]).toMatch(/^[\w-]{36}$/);
    expect(fact('Status')).toBe('Forced out');
    expect(fact('Why forced out')).toBe('Other');
    expect(fact('Note on the force-out')).toBe(WENT);
    expect(fact('Guard')).toBeUndefined();
    expect(fact('Time inside')).toBeUndefined();
    expect(looks()).toBe(2);
    noButton(FORCE_OUT);
    expect(screen.queryByLabelText(NOTE)).toBeNull();
  });

  it('shows the closed visit even if it cannot be loaded again at once', async () => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(PAGE, networkFailure);
    await user.click(button(FORCE_OUT));
    await text(/No network/);
    expect(screen.getByText('The visit is closed.')).toBeVisible();
    // The page still has the old visit, but must not offer to close it.
    noButton(FORCE_OUT);
    await user.click(button('Try again'));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(sent()).toHaveLength(1);
  });

  it('the register is loaded again from its first page, with the same filters', async () => {
    const { user, address } = openAdmin('/admin/visits?status=inside');
    await heading('Visits');
    await user.type(screen.getByLabelText('Search'), 'nair');
    await user.click(button('Show visits'));
    await user.click(await screen.findByRole('link', { name: 'Meera Nair' }));
    await heading('Meera Nair');
    const before = api.count(SEARCH);
    const last = api.bodies(SEARCH).at(-1);
    await user.click(button(FORCE_OUT));
    await fill(user);
    await user.click(button(FORCE_OUT));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(api.count(SEARCH)).toBe(before);

    await user.click(screen.getByRole('link', { name: 'Back to the visits' }));
    await heading('Visits');
    await waitFor(() => expect(api.count(SEARCH)).toBe(before + 1));
    expect(api.bodies(SEARCH).at(-1)).toEqual(last);
    expect(last).toMatchObject({ status: 'inside', search: 'nair' });
    expect(last.cursor).toBeUndefined();
    expect(address()).toContain('status=inside');
    // The other visitor's company matches the search too, and that visit is still open.
    await screen.findByRole('link', { name: 'Karan Shah' });
    expect(screen.queryByRole('link', { name: 'Meera Nair' })).toBeNull();
  });

  it('without a force-out the register keeps its list', async () => {
    const { user } = openAdmin('/admin/visits');
    await user.click(await screen.findByRole('link', { name: 'Meera Nair' }));
    await heading('Meera Nair');
    await user.click(button(FORCE_OUT));
    await user.click(button('Cancel'));
    await user.click(screen.getByRole('link', { name: 'Back to the visits' }));
    await screen.findByRole('link', { name: 'Meera Nair' });
    expect(api.count(SEARCH)).toBe(1);
  });
});

describe('the key of the request', () => {
  it('stays for a retry after a lost reply', async () => {
    const { user } = await openForm();
    await fill(user);
    api.loseReply(FORCE);
    await user.click(button(FORCE_OUT));
    await text(/No network/);
    expect(field(NOTE)).toHaveValue(WENT);
    await user.click(button(FORCE_OUT));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(keys()).toHaveLength(2);
    expect(new Set(keys()).size).toBe(1);
  });

  it('stays after a server fault, also through Cancel', async () => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(FORCE, () => problem(500, 'http_500'));
    await user.click(button(FORCE_OUT));
    await text(/Something went wrong/);
    await user.click(button('Cancel'));
    await user.click(button(FORCE_OUT));
    await user.click(button(FORCE_OUT));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(new Set(keys()).size).toBe(1);
  });

  it.each([
    ['note', (user) => user.type(field(NOTE), '!')],
    ['reason', (user) => user.selectOptions(field(REASON), 'Other')],
  ])('is a new one after another %s', async (_, edit) => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(FORCE, networkFailure);
    await user.click(button(FORCE_OUT));
    await text(/No network/);
    await edit(user);
    // What went wrong is no longer about what the form says.
    gone(/No network/);
    await user.click(button(FORCE_OUT));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(new Set(keys()).size).toBe(2);
  });

  it('is a new one after a refusal', async () => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(FORCE, () => problem(422, 'note_required'));
    await user.click(button(FORCE_OUT));
    await text('Write in the note what happened.');
    await user.click(button(FORCE_OUT));
    await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));
    expect(new Set(keys()).size).toBe(2);
  });

  it('an edit after a lost reply finds the visit closed, with what was sent first', async () => {
    const { user } = await openForm();
    await fill(user);
    api.loseReply(FORCE);
    await user.click(button(FORCE_OUT));
    await text(/No network/);
    await user.type(field(NOTE), ' at six');
    await user.click(button(FORCE_OUT));
    await text(CLOSED);
    await waitFor(() => expect(fact('Note on the force-out')).toBe(WENT));
  });
});

describe('refusals', () => {
  it('a visit that somebody closed meanwhile is loaded again', async () => {
    const { user } = await openForm();
    await fill(user);
    Object.assign(server(), {
      status: 'left',
      check_out_at: '2026-12-28T06:35:30Z',
      exit_guard: 'Sunil',
    });
    await user.click(button(FORCE_OUT));
    await text(CLOSED);
    await waitFor(() => expect(fact('Guard')).toBe('Sunil'));
    expect(fact('Closed by admin')).toBeUndefined();
    expect(looks()).toBe(2);
    gone('The visit is closed.');
    noButton(FORCE_OUT);
  });

  it.each([
    [404, 'visit_not_found', 'This visit was not found.', 1],
    [422, 'note_required', 'Write in the note what happened.', 1],
    [
      422,
      'validation_error',
      'This was not accepted. Choose a reason, and use at most 500 characters for the note.',
      1,
    ],
    [
      409,
      'idempotency_key_reused',
      'This force-out was sent before with other details. The visit was loaded again: see whether it is closed.',
      2,
    ],
    [
      409,
      'idempotency_key_expired',
      'This force-out was first sent more than a day ago. The visit was loaded again: see whether it is closed.',
      2,
    ],
  ])('%i %s in words, keeping the form', async (status, code, message, loads) => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(FORCE, () => problem(status, code));
    await user.click(button(FORCE_OUT));
    await text(message);
    await waitFor(() => expect(button(FORCE_OUT)).toBeEnabled());
    expect(field(NOTE)).toHaveValue(WENT);
    expect(looks()).toBe(loads);
  });

  it('says so above the visit if a used key means that it is closed', async () => {
    const { user } = await openForm();
    await fill(user);
    api.failNext(FORCE, () => {
      Object.assign(server(), { status: 'forced_out', closing_admin: 'Boss' });
      return problem(409, 'idempotency_key_expired');
    });
    await user.click(button(FORCE_OUT));
    await text(/first sent more than a day ago/);
    expect(fact('Closed by admin')).toBe('Boss');
    noButton(FORCE_OUT);
  });

  it('a session that is over leads to the sign-in', async () => {
    const { user } = await openForm();
    await fill(user);
    api.admin.session = null;
    await user.click(button(FORCE_OUT));
    await heading('Admin sign-in');
    expect(server().status).toBe('inside');
  });
});

it('keeps the note, the name and the mobile out of addresses, storage and the console', async () => {
  const consoles = ['log', 'info', 'warn', 'error', 'debug'].map((name) =>
    vi.spyOn(console, name).mockImplementation(() => {}),
  );
  const { user, address, state } = await openForm(`${PAGE}?status=inside`);
  await fill(user, { note: 'Quagga' });
  api.failNext(FORCE, networkFailure);
  await user.click(button(FORCE_OUT));
  await text(/No network/);
  await user.click(button(FORCE_OUT));
  await waitFor(() => expect(fact('Closed by admin')).toBe('Asha Rao'));

  expect(address()).toBe(`${PAGE}?status=inside`);
  const places = [
    window.location.href,
    JSON.stringify([state(), window.history.state]),
    JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    ...api.calls.map((call) => call.url),
    JSON.stringify(consoles.flatMap((spy) => spy.mock.calls)),
  ];
  for (const place of places) {
    for (const secret of ['Quagga', 'Meera', '98765']) expect(place).not.toContain(secret);
  }
  expect(Object.keys(sessionStorage)).toEqual([ADMIN_REFRESH_KEY]);
});

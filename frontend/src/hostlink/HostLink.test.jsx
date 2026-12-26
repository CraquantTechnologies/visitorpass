import { act, fireEvent, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../i18n/en.js';
import hi from '../i18n/hi.js';
import { button, heading } from '../test/app.jsx';
import { installFakeApi, json, networkFailure, problem } from '../test/fakeApi.js';
import { alertInBoth, alertText, noButton } from '../test/guard.jsx';
import { at, linkView, openHostLink, openInSameTab, TOKEN } from '../test/hostlink.jsx';
import { watchOutside } from '../test/outside.js';

const VIEW = '/approval-link/view';
const DECIDE = '/approval-link/decide';

let api;
beforeEach(() => {
  api = installFakeApi();
  api.hostLinks.set(TOKEN, { view: linkView() });
});
afterEach(() => {
  vi.useRealTimers();
  window.history.replaceState(null, '', '/');
});

async function openRequest() {
  const opened = openHostLink();
  await screen.findByRole('button', { name: 'Approve now' });
  return opened;
}

/** Set the phone's clock, leaving the timers alone. */
function clock(time) {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(time);
}

const noButtonsLeft = () => {
  const left = screen.queryAllByRole('button').map((item) => item.textContent);
  expect(left).toEqual(['English', 'हिन्दी']);
};

describe('opening', () => {
  it('takes the token out of the address and shows the request', async () => {
    openHostLink();
    expect(window.location.hash).toBe('');
    expect(window.location.pathname).toBe('/a/');
    await screen.findByRole('button', { name: 'Approve now' });
    const facts = ['Meera Nair', 'Nair Tools', 'Machine service', 'Pune plant', 'Main gate'];
    for (const text of facts) expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByText(/^3:15\s?pm$/i)).toBeVisible();
    expect(screen.getByText(/^Valid until 3:45\s?pm$/i)).toBeVisible();
    expect(api.bodies(VIEW)).toEqual([{ token: TOKEN }]);
  });

  it('leaves out an empty company, and works in Hindi', async () => {
    api.hostLinks.set(TOKEN, { view: linkView({ visitor_company: null }) });
    const { user } = await openRequest();
    expect(screen.queryByText('Company')).toBeNull();
    await user.click(button('हिन्दी'));
    await heading(hi['hostlink.title']);
    expect(button('अभी अप्रूव करें')).toBeVisible();
  });

  it.each(['', '#'])('says that a link with "%s" at the end is not complete', async (hash) => {
    const { user } = openHostLink(hash);
    expect(screen.getByText(en['hostlink.problem.no_token'])).toBeVisible();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi['hostlink.problem.no_token'])).toBeVisible();
    expect(api.calls).toEqual([]);
  });

  it('another link in the same tab shows its own request', async () => {
    api.hostLinks.set('second-token', { view: linkView({ visitor_name: 'Anil Rao' }) });
    await openRequest();
    await openInSameTab('second-token');
    expect(await screen.findByText('Anil Rao')).toBeVisible();
    expect(screen.queryByText('Meera Nair')).toBeNull();
    expect(window.location.hash).toBe('');
    fireEvent.click(button('Approve now'));
    await heading('Your answer');
    expect(api.bodies(DECIDE)[0].token).toBe('second-token');
  });

  it('can be tried again after a network error or a server fault', async () => {
    api.failNext(VIEW, networkFailure, () => json({}, 500));
    const { user } = openHostLink();
    await alertInBoth(user, 'network_error');
    await user.click(button('Try again'));
    await alertInBoth(user, 'unknown');
    await user.click(button('Try again'));
    await screen.findByRole('button', { name: 'Approve now' });
  });

  it('asks search engines not to index it, and only this page', async () => {
    const { unmount } = await openRequest();
    const robots = () => [...document.head.querySelectorAll('meta[name="robots"]')];
    expect(robots().map((meta) => meta.content)).toEqual(['noindex']);
    unmount();
    expect(robots()).toEqual([]);
  });
});

describe('answers', () => {
  it('approve now', async () => {
    const { user } = await openRequest();
    await user.click(button('Approve now'));
    await heading('Your answer');
    expect(screen.getByText('Approved')).toBeVisible();
    expect(api.bodies(DECIDE)).toEqual([{ token: TOKEN, decision: 'approve' }]);
    noButtonsLeft();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi['hostlink.answer.approved'])).toBeVisible();
  });

  it.each([
    ['In 30 minutes', at(10, 30), /^Approved from: Today, 10:30\s?am$/i],
    ['In 1 hour', at(11, 0), /^Approved from: Today, 11:00\s?am$/i],
    ['In 2 hours', at(12, 0), /^Approved from: Today, 12:00\s?pm$/i],
  ])('approve from later: %s', async (label, time, words) => {
    clock(at(10, 0));
    const { user } = await openRequest();
    await user.click(button('Approve from later'));
    expect(button('Approve from this time')).toBeDisabled();
    await user.click(button(label));
    expect(button(label)).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText(words)).toBeVisible();
    expect(api.count(DECIDE)).toBe(0);
    await user.click(button('Approve from this time'));
    await heading('Your answer');
    expect(screen.getByText(words)).toBeVisible();
    expect(api.bodies(DECIDE)).toEqual([
      { token: TOKEN, decision: 'approve_from', approve_from: time.toISOString() },
    ]);
    noButtonsLeft();
  });

  it.each([
    ['15:45', at(15, 45), /^Approved from: Today, 3:45\s?pm$/i],
    ['09:15', at(9, 15, 1), /^Approved from: Tomorrow, 9:15\s?am$/i],
  ])('approve from a picked time: %s', async (value, time, words) => {
    clock(at(10, 0));
    const { user } = await openRequest();
    await user.click(button('Approve from later'));
    fireEvent.change(screen.getByLabelText('Or pick a time'), { target: { value } });
    expect(screen.getByText(words)).toBeVisible();
    await user.click(button('Approve from this time'));
    await heading('Your answer');
    expect(api.bodies(DECIDE)[0].approve_from).toBe(time.toISOString());
  });

  it('refuses the current minute', async () => {
    clock(at(10, 0));
    const { user } = await openRequest();
    await user.click(button('Approve from later'));
    fireEvent.change(screen.getByLabelText('Or pick a time'), { target: { value: '10:00' } });
    expect(screen.getByText(en['hostlink.later.isNow'])).toBeVisible();
    expect(button('Approve from this time')).toBeDisabled();
  });

  it('asks for a new time if the chosen one has passed before sending', async () => {
    clock(at(10, 0));
    const { user } = await openRequest();
    await user.click(button('Approve from later'));
    await user.click(button('In 30 minutes'));
    vi.setSystemTime(at(10, 31));
    await user.click(button('Approve from this time'));
    await alertInBoth(user, 'approve_from_invalid');
    expect(button('Approve from this time')).toBeDisabled();
    expect(api.count(DECIDE)).toBe(0);
  });

  it.each([
    ['without a note', '', {}],
    ['with a note', '  Come on Monday ', { note: 'Come on Monday' }],
  ])('reject %s', async (_, note, sent) => {
    const { user } = await openRequest();
    await user.click(button('Reject'));
    const field = screen.getByLabelText('Note for the guard (optional)');
    expect(field).toHaveAttribute('maxlength', '500');
    if (note) await user.type(field, note);
    await user.click(button('Reject'));
    await heading('Your answer');
    expect(screen.getByText('Rejected')).toBeVisible();
    expect(api.bodies(DECIDE)).toEqual([{ token: TOKEN, decision: 'reject', ...sent }]);
    noButtonsLeft();
  });

  it('a pasted tab in the note becomes a space, and new lines stay', async () => {
    const { user } = await openRequest();
    await user.click(button('Reject'));
    const field = screen.getByLabelText('Note for the guard (optional)');
    fireEvent.change(field, { target: { value: 'Not\ttoday\nMonday' } });
    await user.click(button('Reject'));
    await heading('Your answer');
    expect(api.bodies(DECIDE)[0].note).toBe('Not today\nMonday');
  });

  it('a double click sends one decision, and all buttons wait for the reply', async () => {
    await openRequest();
    let reply;
    api.failNext(DECIDE, () => new Promise((resolve) => (reply = resolve)));
    const approve = button('Approve now');
    act(() => {
      approve.click();
      approve.click();
    });
    await vi.waitFor(() => expect(api.count(DECIDE)).toBe(1));
    for (const name of ['Please wait…', 'Approve from later', 'Reject']) {
      expect(button(name)).toBeDisabled();
    }
    await act(async () => reply(json({ state: 'approved', approve_from: null })));
    await heading('Your answer');
    expect(api.count(DECIDE)).toBe(1);
  });
});

describe('refusals', () => {
  const FINAL = [
    [404, 'link_not_found'],
    [410, 'link_expired'],
    [410, 'link_replaced'],
    [409, 'visit_not_open'],
    [409, 'approval_already_decided'],
  ];

  async function shows(user, code) {
    expect(await screen.findByText(en[`hostlink.problem.${code}`])).toBeVisible();
    noButtonsLeft();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(hi[`hostlink.problem.${code}`])).toBeVisible();
  }

  it.each(FINAL)('on opening: %i %s', async (status, code) => {
    api.failNext(VIEW, () => problem(status, code));
    const { user } = openHostLink();
    await shows(user, code);
  });

  it.each(FINAL)('on answering: %i %s', async (status, code) => {
    const { user } = await openRequest();
    api.failNext(DECIDE, () => problem(status, code));
    await user.click(button('Approve now'));
    await shows(user, code);
  });

  it.each([
    [{ state: 'approved', approve_from: null }, /^Already answered: Approved$/],
    [{ state: 'rejected', approve_from: null }, /^Already answered: Rejected$/],
    [
      { state: 'approved_from', approve_from: at(15, 45).toISOString() },
      /^Already answered: Approved from: Today, 3:45\s?pm$/i,
    ],
  ])('link_used shows the earlier answer, not an error: %o', async (answer, words) => {
    api.hostLinks.set(TOKEN, { view: linkView(), answer });
    const { user } = openHostLink();
    expect(await screen.findByText(words)).toBeVisible();
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
    noButtonsLeft();
    await user.click(button('हिन्दी'));
    expect(screen.getByText(/^जवाब पहले ही दिया जा चुका है: /)).toBeVisible();
  });

  it('approve_from_invalid keeps the step open for another time', async () => {
    const { user } = await openRequest();
    await user.click(button('Approve from later'));
    await user.click(button('In 1 hour'));
    api.failNext(DECIDE, () => problem(422, 'approve_from_invalid'));
    await user.click(button('Approve from this time'));
    await alertInBoth(user, 'approve_from_invalid');
    await user.click(button('In 2 hours'));
    expect(screen.getByRole('alert')).toBeEmptyDOMElement();
    await user.click(button('Approve from this time'));
    await heading('Your answer');
  });

  it.each([
    ['network_error', networkFailure],
    ['unknown', () => json({}, 500)],
  ])('%s keeps the note, and the host can press again', async (code, failure) => {
    const { user } = await openRequest();
    await user.click(button('Reject'));
    await user.type(screen.getByLabelText('Note for the guard (optional)'), 'Monday');
    api.failNext(DECIDE, failure);
    await user.click(button('Reject'));
    await alertInBoth(user, code);
    await user.click(button('Reject'));
    await heading('Your answer');
    expect(api.bodies(DECIDE).map((body) => body.note)).toEqual(['Monday', 'Monday']);
  });

  it('a second press after a lost reply ends on the first answer', async () => {
    const { user } = await openRequest();
    api.loseReply(DECIDE);
    await user.click(button('Approve now'));
    await alertText('No network.');
    await user.click(button('Reject'));
    await user.click(button('Reject'));
    expect(await screen.findByText('Already answered: Approved')).toBeVisible();
    noButton('Reject');
    for (const call of api.calls) expect(call.headers).not.toHaveProperty('Idempotency-Key');
  });
});

it('leaves a guard’s session on the same phone alone', async () => {
  api.resume();
  const before = { ...localStorage };
  const { user } = await openRequest();
  await user.click(button('Approve now'));
  await heading('Your answer');
  expect(api.calls.map((call) => call.path)).toEqual([VIEW, DECIDE]);
  for (const call of api.calls) expect(call.token).toBeUndefined();
  expect(localStorage).toMatchObject(before);
});

it('the token, names and note reach no console, URL, storage or page text', async () => {
  const outside = watchOutside(api);
  const { user } = await openRequest();
  await user.click(button('Reject'));
  await user.type(screen.getByLabelText('Note for the guard (optional)'), 'Monday');
  api.failNext(DECIDE, () => json({}, 500));
  await user.click(button('Reject'));
  await alertText('Something went wrong.');
  expect(document.documentElement.outerHTML).not.toContain(TOKEN);
  await user.click(button('Reject'));
  await heading('Your answer');
  expect(document.documentElement.outerHTML).not.toContain(TOKEN);
  for (const secret of [TOKEN, 'Meera', 'Monday']) expect(outside()).not.toContain(secret);
  expect(JSON.stringify(window.history.state)).not.toContain(TOKEN);
});

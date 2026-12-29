// What the settings screen knows about each setting. The limits and defaults come from the server.

/** The groups of the screen, and the settings in each. note is a text shown under the field. */
export const GROUPS = [
  { name: 'otp', settings: [{ name: 'otp_at_check_in' }, { name: 'otp_at_check_out' }] },
  { name: 'mobile', settings: [{ name: 'allowed_country_codes', note: true }] },
  {
    name: 'times',
    settings: [
      { name: 'approval_expiry_minutes', note: true },
      { name: 'guard_session_hours', note: true },
    ],
  },
];

const REASONS = ['wrong_type', 'out_of_range', 'bad_code', 'duplicate', 'empty', 'too_many'];

/** A value as the form holds it: on, off, 6 or "+91, +971". */
export function textOf(value) {
  if (typeof value === 'boolean') return value ? 'on' : 'off';
  return Array.isArray(value) ? value.join(', ') : String(value);
}

/** The value for the server. What cannot be read goes as it was typed: the server says why not. */
export function valueOf(text, { value: seen }) {
  if (typeof seen === 'boolean') return text === 'on';
  if (Array.isArray(seen)) return text.split(/[\s,]+/).filter(Boolean);
  return /^\s*-?\d+\s*$/.test(text) ? Number(text) : text.trim();
}

/** A value in words, such as "6 hours". */
export function shown(t, name, value) {
  if (typeof value === 'boolean') return t(value ? 'admin.settings.on' : 'admin.settings.off');
  if (Array.isArray(value)) return textOf(value);
  return t(`admin.settings.${name}.value`, { value });
}

/** Null for a setting that is on or off. */
export function limitsOf(t, name, { minimum, maximum }) {
  return minimum === null ? null : t(`admin.settings.${name}.limits`, { minimum, maximum });
}

const same = (one, other) => JSON.stringify(one) === JSON.stringify(other);

/** Only what differs from what the admin saw, each with that value: the body of the request. */
export function changesOf(settings, typed) {
  return Object.fromEntries(
    Object.entries(typed)
      .map(([name, text]) => {
        const expected_value = settings[name].value;
        return [name, { value: valueOf(text, settings[name]), expected_value }];
      })
      .filter(([, change]) => !same(change.value, change.expected_value)),
  );
}

/** The settings that somebody else changed between two replies: [name, old value, new value]. */
export const changedBetween = (before, after) =>
  Object.keys(before)
    .filter((name) => name in after && !same(before[name].value, after[name].value))
    .map((name) => [name, before[name].value, after[name].value]);

/** What the risky changes lead to, one text each. Empty if nothing needs a question. */
export function consequencesOf(t, changes) {
  const texts = [];
  for (const name of ['otp_at_check_in', 'otp_at_check_out']) {
    if (name in changes) {
      texts.push(t(`admin.settings.${name}.${changes[name].value ? 'turnOn' : 'turnOff'}`));
    }
  }
  if (changes.allowed_country_codes) {
    const { value: codes, expected_value: seen } = changes.allowed_country_codes;
    const removed = seen.filter((code) => !codes.includes(code));
    if (removed.length > 0) {
      texts.push(t('admin.settings.removeCodes', { codes: removed.join(', ') }));
    }
    if (codes.length > 0 && codes[0] !== seen[0]) {
      texts.push(t('admin.settings.newDefaultCode', { from: seen[0], to: codes[0] }));
    }
  }
  return texts;
}

/** Why the server did not take a value, in words. */
export function reasonOf(t, { setting, reason }, settings) {
  if (!REASONS.includes(reason)) return t('admin.settings.reason.other');
  const { minimum, maximum } = settings[setting] ?? {};
  return t(`admin.settings.reason.${reason}`, { minimum, maximum });
}

/** For example UTC+5:30. */
export function offsetText(minutes) {
  const size = Math.abs(minutes);
  const clock = `${Math.floor(size / 60)}:${String(size % 60).padStart(2, '0')}`;
  return `UTC${minutes < 0 ? '-' : '+'}${clock}`;
}

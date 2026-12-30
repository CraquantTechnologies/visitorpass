import { sendSignedIn } from '../../api/session.js';
import { useLanguage } from '../../i18n/context.js';
import Icon from '../../ui/Icon.jsx';
import Screen from '../Screen.jsx';
import { useAction } from '../useAction.js';
import { CONSENT_VERSION } from './consent.js';
import { NO_SENDS } from './draft.js';
import StepButtons from './StepButtons.jsx';

const TYPES = ['visitor', 'vendor', 'contractor', 'delivery', 'interview', 'other'];
const ID_TYPES = ['aadhaar', 'pan', 'driving_licence', 'voter_id', 'passport', 'other'];
const OTP_AGAIN = new Set(['otp_required', 'otp_token_invalid', 'visitor_otp_expired']);
// This entry's key is spent, so sending it again can never work.
const KEY_SPENT = new Set(['idempotency_key_reused', 'idempotency_key_expired']);

function visitBody({ form, ...entry }) {
  return {
    mobile: entry.mobile,
    visitor_id: entry.visitorId,
    visitor_name: form.name.trim(),
    visitor_company: form.company.trim() || null,
    visitor_type: form.type,
    purpose: form.purpose.trim(),
    id_type: form.idType || null,
    id_last4: form.idType ? form.idLast4 : null,
    host_id: entry.host?.id, // left out without a host
    photo_token: entry.photoToken,
    otp_token: entry.otpToken,
    consent_version: CONSENT_VERSION,
    consent_accepted: entry.consent,
  };
}

export default function Details({ entry, update, go, cancel, onNoShift, onNewEntry }) {
  const { t } = useLanguage();
  const { busy, error, run } = useAction(entry.notice);
  const { form } = entry;

  const hostName = entry.host?.name ?? t('host.none');

  const complete =
    form.name.trim() !== '' &&
    form.type !== '' &&
    form.purpose.trim() !== '' &&
    (form.idType === '' || form.idLast4.length === 4);

  const set = (name, value) => update({ form: { ...form, [name]: value } });
  const field = (name) => ({
    value: form[name],
    disabled: busy,
    onChange: (event) => set(name, event.target.value),
  });
  const text = { type: 'text', autoComplete: 'off' };

  function submit(event) {
    event.preventDefault();
    if (!complete || busy) return;
    run(
      async () => {
        const visit = await sendSignedIn('/visits', {
          method: 'POST',
          body: visitBody(entry),
          headers: { 'Idempotency-Key': entry.key },
        });
        go('pass', { visit });
      },
      (failure, caught) => {
        if (failure === 'no_open_shift') onNoShift(failure);
        else if (OTP_AGAIN.has(failure)) {
          const again = { otpToken: null, otpSends: NO_SENDS, returnTo: 'details' };
          go('otp', { ...again, notice: failure });
        } else if (failure === 'already_checked_in') {
          go('inside', { inside: caught.details.visit_id ? caught.details : null });
        } else if (failure === 'photo_invalid') {
          go('photo', { photo: null, photoToken: null, notice: failure });
        } else {
          if (failure === 'host_not_found') update({ host: null });
          // Keep the name, but register a new person.
          if (failure === 'visitor_not_found') update({ visitorId: null });
          return false;
        }
        return true;
      },
    );
  }

  return (
    <Screen title={t('details.title')} error={error}>
      <form onSubmit={submit} autoComplete="off">
        <label className="field">
          {t('details.name')}
          <input {...text} {...field('name')} maxLength={100} autoCapitalize="words" />
        </label>
        <label className="field">
          {t('entry.optional', { label: t('details.company') })}
          <input {...text} {...field('company')} maxLength={100} autoCapitalize="words" />
        </label>
        <label className="field">
          {t('details.type')}
          <select {...field('type')}>
            <option value="">{t('details.chooseType')}</option>
            {TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`details.type.${type}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          {t('details.purpose')}
          <input {...text} {...field('purpose')} maxLength={500} />
        </label>
        <label className="field">
          {t('entry.optional', { label: t('details.idType') })}
          <select {...field('idType')}>
            <option value="">{t('details.noId')}</option>
            {ID_TYPES.map((type) => (
              <option key={type} value={type}>
                {t(`details.id.${type}`)}
              </option>
            ))}
          </select>
        </label>
        {form.idType !== '' && (
          <label className="field">
            {t('details.idLast4')}
            <input
              {...text}
              {...field('idLast4')}
              className="code"
              maxLength={4}
              autoCapitalize="characters"
              spellCheck={false}
              onChange={(event) =>
                set('idLast4', event.target.value.replace(/[^a-z0-9]/gi, '').toUpperCase())
              }
            />
          </label>
        )}
        <span className="label">{t('entry.optional', { label: t('out.host') })}</span>
        <button
          type="button"
          className="choice"
          aria-label={`${t('out.host')}: ${hostName}`}
          disabled={busy}
          onClick={() => go('host')}
        >
          <span>{hostName}</span>
          <Icon name="next" />
        </button>
        {!KEY_SPENT.has(error) && (
          <button type="submit" className="primary" disabled={!complete || busy}>
            {busy ? t('common.wait') : t('details.submit')}
          </button>
        )}
      </form>
      {KEY_SPENT.has(error) && (
        <button type="button" className="primary" onClick={onNewEntry}>
          {t('details.newEntry')}
        </button>
      )}
      <StepButtons busy={busy} onBack={() => go('photo')} onCancel={cancel} />
    </Screen>
  );
}

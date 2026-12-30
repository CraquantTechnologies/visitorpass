import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import Screen from '../../guard/Screen.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';
import { useAdmin } from '../context.js';
import Status from '../Status.jsx';
import { useLoad } from '../useLoad.js';
import ForceOut, { NEW_FORCE_OUT } from './ForceOut.jsx';
import Timeline from './Timeline.jsx';
import VisitPhoto from './VisitPhoto.jsx';

const MINUTE_MS = 60_000;
// Nobody can tell from these whether the visit is closed by now, so it is loaded again.
const LOAD_AGAIN = ['visit_not_open', 'idempotency_key_reused', 'idempotency_key_expired'];

/** A label and its value. Nothing at all where there is no value. */
function Fact({ label, children }) {
  if (!children) return null;
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

/**
 * Everything about one visit, with the full mobile. The server audits every opening. onClosed:
 * the register's list is out of date.
 */
export default function VisitDetail({ id, onClosed }) {
  const { t } = useLanguage();
  const { search, state } = useLocation();
  // From a report or the audit trail. Only an address, which never holds a search text.
  const from = state?.from;
  const path = `/admin/visits/${encodeURIComponent(id)}`;
  const { data: visit, error, reload } = useLoad(() => adminSession.sendSignedIn(path));
  const { busy, error: refused, setError: setRefused, run } = useAction();
  const [draft, setDraft] = useState(NEW_FORCE_OUT);
  const [closed, setClosed] = useState(false); // known before the visit is loaded again
  const [done, setDone] = useState(false);
  const change = (patch) => setDraft((current) => ({ ...current, ...patch }));

  /** Close the visit. A lost reply or a server fault keeps the key, so the same press can repeat. */
  function forceOut() {
    const key = draft.key ?? crypto.randomUUID();
    change({ key });
    return run(async () => {
      try {
        await adminSession.sendSignedIn(`${path}/force-out`, {
          method: 'POST',
          body: { reason_code: draft.reason, note: draft.note.trim() },
          headers: { 'Idempotency-Key': key },
        });
      } catch (caught) {
        if (caught.status >= 400 && caught.status < 500) change({ key: null });
        if (LOAD_AGAIN.includes(caught.code)) {
          if (caught.code === 'visit_not_open') setClosed(true);
          onClosed();
          await reload();
        }
        throw caught;
      }
      setClosed(true);
      setDone(true);
      setDraft(NEW_FORCE_OUT);
      onClosed();
      await reload();
    });
  }

  // An address that holds no ID at all.
  const shown = error === 'validation_error' ? 'visit_not_found' : error;
  // Here it can only be the reason or the note.
  const problem = refused === 'validation_error' ? 'force_out_invalid' : refused;
  const isOpen = visit?.status === 'inside' && !closed;
  const asking = isOpen && draft.open;

  return (
    <Screen title={visit ? visit.visitor_name : t('admin.visit.title')} error={shown ?? (asking ? null : problem)}>
      <p>
        <Link to={from ?? { pathname: '/admin/visits', search }}>
          {t(from ? 'admin.visit.backToList' : 'admin.visit.back')}
        </Link>
      </p>
      <p role="status">{done && t('admin.force.done')}</p>
      {!visit && !error && <p>{t('common.wait')}</p>}
      {shown && shown !== 'visit_not_found' && (
        <button type="button" className="primary" onClick={reload}>
          {t('common.retry')}
        </button>
      )}
      {visit && (
        <div className="visit">
          <Visitor visit={visit} />
          <Entry visit={visit} />
          <Exit visit={visit}>
            {asking && (
              <ForceOut
                visit={visit}
                draft={draft}
                busy={busy}
                error={problem}
                onChange={(patch) => {
                  setRefused(null);
                  change(patch);
                }}
                onSend={forceOut}
              />
            )}
            {isOpen && !asking && (
              <button type="button" className="danger-text" onClick={() => change({ open: true })}>
                {t('force.title')}
              </button>
            )}
          </Exit>
          {visit.approval && <Approval approval={visit.approval} />}
          <Section title={t('admin.photo.title')}>
            <p className="hint">{t('admin.photo.hint')}</p>
            <VisitPhoto visitId={id} which="entry" />
            {visit.has_exit_photo && <VisitPhoto visitId={id} which="exit" />}
          </Section>
          <Section title={t('admin.timeline.title')}>
            <Timeline events={visit.timeline} />
          </Section>
        </div>
      )}
    </Screen>
  );
}

function Visitor({ visit }) {
  const { t } = useLanguage();
  return (
    <Section title={t('admin.visit.visitor')}>
      <dl>
        <Fact label={t('details.name')}>{visit.visitor_name}</Fact>
        <Fact label={t('details.company')}>{visit.visitor_company}</Fact>
        <Fact label={t('admin.visit.mobile')}>{visit.mobile}</Fact>
        <Fact label={t('details.type')}>{t(`details.type.${visit.visitor_type}`)}</Fact>
        <Fact label={t('details.purpose')}>{visit.purpose}</Fact>
        <Fact label={t('details.idType')}>
          {visit.id_type &&
            t('admin.visit.id', { type: t(`details.id.${visit.id_type}`), last4: visit.id_last4 })}
        </Fact>
      </dl>
    </Section>
  );
}

function Entry({ visit }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  return (
    <Section title={t('admin.visit.entry')}>
      <dl>
        <Fact label={t('admin.visits.checkIn')}>{clock.formatTime(visit.check_in_at)}</Fact>
        <Fact label={t('admin.filters.site')}>{visit.site_name}</Fact>
        <Fact label={t('out.entryGate')}>{visit.gate_name}</Fact>
        <Fact label={t('admin.visit.guard')}>{visit.entry_guard}</Fact>
        <Otp step={visit.otp_entry} />
        <Fact label={t('admin.visit.consent')}>
          {t('admin.visit.consentAt', {
            version: visit.consent_version,
            time: clock.formatTime(visit.consent_at),
          })}
        </Fact>
      </dl>
    </Section>
  );
}

function Exit({ visit, children }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const minutes = Math.floor(
    (new Date(visit.check_out_at) - new Date(visit.check_in_at)) / MINUTE_MS,
  );
  return (
    <Section title={t('admin.visit.exit')}>
      <dl>
        <Fact label={t('admin.visits.status')}>
          <Status of={visit.status}>{t(`admin.status.${visit.status}`)}</Status>
        </Fact>
        <Fact label={t('admin.visits.checkOut')}>
          {visit.check_out_at && clock.formatTime(visit.check_out_at)}
        </Fact>
        {/* Nobody knows when a visitor who was forced out really left. */}
        <Fact label={t('admin.visit.duration')}>
          {visit.status === 'left' &&
            minutes >= 0 &&
            t('out.duration', { hours: Math.floor(minutes / 60), minutes: minutes % 60 })}
        </Fact>
        <Fact label={t('out.exitGate')}>{visit.exit_gate_name}</Fact>
        <Fact label={t('admin.visit.guard')}>{visit.exit_guard}</Fact>
        <Fact label={t('admin.visit.closedByAdmin')}>{visit.closing_admin}</Fact>
        {visit.otp_exit && <Otp step={visit.otp_exit} />}
        <Fact label={t('admin.visit.forceReason')}>
          {visit.force_out_reason && t(`force.reason.${visit.force_out_reason}`)}
        </Fact>
        <Fact label={t('admin.visit.forceNote')}>{visit.force_out_note}</Fact>
      </dl>
      {children}
    </Section>
  );
}

function Otp({ step }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  return (
    <>
      <Fact label={t('admin.visit.otp')}>
        {step.status === 'verified' && step.verified_at
          ? t('admin.otp.verifiedAt', { time: clock.formatTime(step.verified_at) })
          : t(`admin.otp.${step.status}`)}
      </Fact>
      <Fact label={t('admin.visit.overrideReason')}>
        {step.override_reason && t(`otp.reason.${step.override_reason}`)}
      </Fact>
      <Fact label={t('admin.visit.overrideNote')}>{step.override_note}</Fact>
    </>
  );
}

function Approval({ approval }) {
  const { t } = useLanguage();
  const { clock } = useAdmin();
  const time = (iso) => iso && clock.formatTime(iso);
  return (
    <Section title={t('approval.title')}>
      <dl>
        <Fact label={t('out.host')}>{approval.host_name}</Fact>
        <Fact label={t('admin.visits.approval')}>
          <Status of={approval.state}>
            {t(`approval.state.${approval.state}`, { time: time(approval.approve_from) })}
          </Status>
        </Fact>
        <Fact label={t('admin.visit.asked')}>{time(approval.requested_at)}</Fact>
        <Fact label={t('admin.visit.answered')}>{time(approval.decided_at)}</Fact>
        <Fact label={t('admin.visit.hostNote')}>{approval.note}</Fact>
      </dl>
      <h3>{t('admin.visit.links')}</h3>
      <ol className="timeline">
        {approval.links.map((link) => (
          <li key={link.sent_at}>
            <strong>{t(`admin.sms.${link.sms_status}`)}</strong>
            <small>
              {time(link.sent_at)} · {link.sent_by}
            </small>
            {link.used_at && (
              <small>{t('admin.visit.linkUsed', { time: time(link.used_at) })}</small>
            )}
            {link.replaced_at && (
              <small>{t('admin.visit.linkReplaced', { time: time(link.replaced_at) })}</small>
            )}
          </li>
        ))}
      </ol>
    </Section>
  );
}

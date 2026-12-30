import { useLanguage } from '../../i18n/context.js';
import { formatCount } from '../numbers.js';
import { useVerification } from './useVerification.js';

/** Checks that nobody changed or removed an event of the audit trail. */
export default function VerifyChain() {
  const { t, tError } = useLanguage();
  const { phase, reply, error, start, goOn, stop } = useVerification();
  const idle = phase === 'idle';
  const unfinished = reply !== null && !reply.done;
  const broken = reply !== null && reply.broken_seq !== null;

  return (
    <section>
      <h2>{t('admin.verify.title')}</h2>
      <p className="hint">{t('admin.verify.hint')}</p>
      <div className="actions">
        {idle && unfinished && (
          <button type="button" className="primary" onClick={goOn}>
            {t('admin.verify.goOn')}
          </button>
        )}
        {idle ? (
          <button type="button" onClick={start}>
            {t(unfinished ? 'admin.verify.again' : 'admin.verify.start')}
          </button>
        ) : (
          <button type="button" disabled={phase === 'stopping'} onClick={stop}>
            {t(phase === 'stopping' ? 'common.wait' : 'admin.verify.stop')}
          </button>
        )}
      </div>
      {/* Outside the status below, or a screen reader would read out every step. */}
      {unfinished && (
        <p>
          <progress
            aria-label={t('admin.verify.progress')}
            value={reply.checked_to}
            max={reply.until}
          />{' '}
          {t('admin.verify.checked', {
            count: formatCount(reply.checked_to),
            total: formatCount(reply.until),
          })}
        </p>
      )}
      <div role="alert" className="alert">
        {error && <p>{tError(error)}</p>}
        {broken && (
          <p>
            {t(`admin.verify.broken.${reply.problem}`, { number: formatCount(reply.broken_seq) })}{' '}
            {t('admin.verify.brokenHelp')}
          </p>
        )}
      </div>
      <p role="status" className={reply?.done && !broken ? 'good' : undefined}>
        {!idle && !unfinished && t('common.wait')}
        {idle && unfinished && !error && t('admin.verify.stopped')}
        {reply?.done && !broken && t('admin.verify.ok', { count: formatCount(reply.checked_to) })}
      </p>
    </section>
  );
}

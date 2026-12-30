import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { send } from '../api/client.js';
import Screen from '../guard/Screen.jsx';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';
import Icon from '../ui/Icon.jsx';
import Request from './Request.jsx';

const ANSWERS = new Set(['approved', 'approved_from', 'rejected']);
const ICONS = { approved: 'check', approved_from: 'clock', rejected: 'cross' };
// Nothing on this page can help any more; each has its own text with a next step.
const FINAL = new Set([
  'link_not_found',
  'link_expired',
  'link_replaced',
  'visit_not_open',
  'approval_already_decided',
]);

/** Read the token after the # and take it out of the address bar and the history. */
function takeToken() {
  const { hash, pathname, search } = window.location;
  if (hash) window.history.replaceState(window.history.state, '', pathname + search);
  return hash.slice(1);
}

/**
 * The public page behind the link in the host's SMS (docs/decisions/0012). There is no sign-in: the
 * token is the key. It is kept in memory only, and sent only in the body of a request.
 */
export default function HostLink() {
  const [token, setToken] = useState(null); // null until the address was read, '' without a token

  // Before the first paint. Another link opened in the same tab changes the hash only, without
  // loading the page again.
  useLayoutEffect(() => {
    const take = () => {
      const found = takeToken();
      setToken((current) => found || (current ?? ''));
    };
    take();
    window.addEventListener('hashchange', take);
    return () => window.removeEventListener('hashchange', take);
  }, []);

  // Only this page: the guard's pages keep the shared index.html as it is.
  useEffect(() => {
    const robots = document.createElement('meta');
    robots.name = 'robots';
    robots.content = 'noindex';
    document.head.append(robots);
    return () => robots.remove();
  }, []);

  if (token === null) return null;
  if (token === '') return <Problem code="no_token" />;
  return <OneLink key={token} token={token} />;
}

function OneLink({ token }) {
  const { t } = useLanguage();
  const { busy, error, setError, run } = useAction();
  const [view, setView] = useState(null);
  const [answer, setAnswer] = useState(null); // { state, approve_from, earlier }
  const [problem, setProblem] = useState(null); // one of FINAL
  const deciding = useRef(false);

  /** Send one request with the token. A clear refusal ends the page; others can be tried again. */
  const ask = (path, body, onReply) =>
    run(
      async () => onReply(await send(path, { method: 'POST', body: { token, ...body } })),
      (failure, caught) => {
        if (failure === 'link_used') {
          // The host's own earlier answer, perhaps from a press whose reply was lost.
          if (ANSWERS.has(caught.details.state)) setAnswer({ ...caught.details, earlier: true });
          else setProblem('approval_already_decided');
        } else if (FINAL.has(failure)) setProblem(failure);
        else return false;
        return true;
      },
    );

  const load = () => ask('/approval-link/view', {}, setView);

  const first = useRef(load);
  useEffect(() => {
    const timer = setTimeout(() => first.current(), 0);
    return () => clearTimeout(timer);
  }, []);

  async function decide(decision, extra) {
    if (deciding.current) return; // one press, one decision
    deciding.current = true;
    await ask('/approval-link/decide', { decision, ...extra }, setAnswer);
    deciding.current = false;
  }

  if (problem) return <Problem code={problem} />;
  if (answer) return <Answer answer={answer} />;
  if (view) {
    return <Request view={view} busy={busy} error={error} setError={setError} onDecide={decide} />;
  }
  return (
    <Screen title={t('hostlink.title')} error={error}>
      {error ? (
        <button type="button" className="primary" onClick={load}>
          {t('common.retry')}
        </button>
      ) : (
        <p>{t('common.wait')}</p>
      )}
    </Screen>
  );
}

function Problem({ code }) {
  const { t } = useLanguage();
  return (
    <Screen title={t('hostlink.problem')}>
      <p className="notice wait">
        <Icon name="clock" />
        <span>{t(`hostlink.problem.${code}`)}</span>
      </p>
    </Screen>
  );
}

function Answer({ answer }) {
  const { t, formatDayTime } = useLanguage();
  const time = answer.approve_from ? formatDayTime(answer.approve_from) : '';
  const words = t(`hostlink.answer.${answer.state}`, { time });
  return (
    <Screen title={t('hostlink.answer')}>
      <strong className={`answer ${answer.state}`}>
        <Icon name={ICONS[answer.state]} />
        <span>{answer.earlier ? t('hostlink.answer.earlier', { answer: words }) : words}</span>
      </strong>
      <p>{t('hostlink.answer.done')}</p>
    </Screen>
  );
}

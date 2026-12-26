import { useCallback, useEffect, useRef, useState } from 'react';

import { errorCode } from '../../api/client.js';
import { useLanguage } from '../../i18n/context.js';
import Screen from '../Screen.jsx';
import { post } from './sendCode.js';
import StepButtons from './StepButtons.jsx';

const PAGE_SIZE = 50;
const TYPING_MS = 300;

/** The active hosts of the site whose name holds the text, or all of them without a text. */
function useHosts(search) {
  // The last reply and the text it was for: { search, hosts, nextCursor, error }
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(true);
  const newest = useRef(0); // only the newest request may change the list

  const load = useCallback(
    async (before = null) => {
      newest.current += 1;
      const mine = newest.current;
      setBusy(true);
      const cursor = before?.nextCursor ?? null;
      const kept = before?.hosts ?? [];
      let next;
      try {
        // The text goes in the body only: it may be a mobile, and access logs print URLs.
        const reply = await post('/hosts/search', { search, cursor, limit: PAGE_SIZE });
        const hosts = [...kept, ...reply.hosts];
        next = { search, hosts, nextCursor: reply.next_cursor, error: null };
      } catch (caught) {
        next = { search, hosts: kept, nextCursor: cursor, error: errorCode(caught) };
      }
      if (mine !== newest.current) return;
      setResult(next);
      setBusy(false);
    },
    [search],
  );

  useEffect(() => {
    // Wait until the guard stops typing. The whole list needs no typing, so it comes at once.
    const timer = setTimeout(load, search === '' ? 0 : TYPING_MS);
    return () => {
      clearTimeout(timer);
      newest.current += 1; // another text, or the screen closed: ignore what is on its way
    };
  }, [load, search]);

  const current = result?.search === search ? result : null;
  return {
    hosts: result?.hosts ?? [],
    nextCursor: current?.nextCursor ?? null,
    error: current?.error ?? null,
    loaded: current !== null && current.error === null,
    busy: busy || current === null,
    loadMore: () => load(current),
    retry: () => load(current.nextCursor ? current : null),
  };
}

/** Whom the visitor wants to meet, if anyone. Goes back to the filled form either way. */
export default function PickHost({ go, cancel }) {
  const { t } = useLanguage();
  const [text, setText] = useState('');
  const { hosts, nextCursor, error, loaded, busy, loadMore, retry } = useHosts(text.trim());
  const choose = (host) => go('details', { host });

  return (
    <Screen title={t('host.title')} error={error}>
      <button type="button" className="primary" onClick={() => choose(null)}>
        {t('host.none')}
      </button>
      <label className="field">
        {t('onSite.filter')}
        <input
          type="text"
          autoComplete="off"
          maxLength={100}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      </label>
      <p role="status">
        {busy && t('common.wait')}
        {!busy && loaded && hosts.length === 0 && t('host.noMatch')}
      </p>
      <ul className="people">
        {hosts.map((host) => (
          <li key={host.id}>
            <button type="button" onClick={() => choose(host)}>
              {host.name} {host.department && <small>{host.department}</small>}
            </button>
          </li>
        ))}
      </ul>
      {error && (
        <button type="button" disabled={busy} onClick={retry}>
          {t('common.retry')}
        </button>
      )}
      {!error && nextCursor && (
        <button type="button" disabled={busy} onClick={loadMore}>
          {t('onSite.more')}
        </button>
      )}
      <StepButtons onBack={() => go('details')} onCancel={cancel} />
    </Screen>
  );
}

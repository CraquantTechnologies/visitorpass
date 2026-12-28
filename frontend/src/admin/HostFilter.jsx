import { useEffect, useState } from 'react';

import { adminSession } from '../api/adminSession.js';
import { errorCode } from '../api/client.js';
import { useLanguage } from '../i18n/context.js';
import Field from './Field.jsx';

const TYPING_MS = 300;
const MOST = 10;

/** One host, found by name. Also those no longer active, because old visits name them. */
export default function HostFilter({ host, onChange }) {
  const { t, tError } = useLanguage();
  const [text, setText] = useState('');
  const [reply, setReply] = useState(null); // { search, hosts, more, error }
  const search = text.trim();

  useEffect(() => {
    if (search === '') return undefined;
    let stale = false;
    // Wait until the admin stops typing. The name goes in the body: access logs print addresses.
    const timer = setTimeout(async () => {
      let next;
      try {
        const page = await adminSession.sendSignedIn('/admin/hosts/search', {
          method: 'POST',
          body: { search, limit: MOST },
        });
        next = { search, hosts: page.hosts, more: page.next_cursor !== null };
      } catch (caught) {
        next = { search, hosts: [], error: errorCode(caught) };
      }
      if (!stale) setReply(next);
    }, TYPING_MS);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [search]);

  if (host) {
    return (
      <div className="host-filter">
        <p className="label">{t('admin.filters.host')}</p>
        <p>{host.name}</p>
        <button type="button" onClick={() => onChange(null)}>
          {t('admin.filters.anyHost')}
        </button>
      </div>
    );
  }

  function choose(found) {
    setText('');
    onChange({ id: found.id, name: found.name });
  }

  const found = search !== '' && reply?.search === search ? reply : null;
  return (
    <div className="host-filter">
      <Field
        label={t('admin.filters.host')}
        placeholder={t('admin.filters.findHost')}
        maxLength={100}
        autoComplete="off"
        value={text}
        onChange={setText}
        onKeyDown={(event) => {
          // Enter would send the whole form without the host.
          if (event.key === 'Enter') event.preventDefault();
        }}
      />
      <p role="status">
        {search !== '' && !found && t('common.wait')}
        {found?.error && tError(found.error)}
        {found && !found.error && found.hosts.length === 0 && t('host.noMatch')}
        {found?.more && t('admin.filters.moreHosts')}
      </p>
      {found?.hosts.length > 0 && (
        <ul className="people">
          {found.hosts.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => choose(item)}>
                {item.active ? item.name : t('admin.filters.inactive', { name: item.name })}{' '}
                {item.department && <small>{item.department}</small>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

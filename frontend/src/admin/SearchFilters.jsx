import { useState } from 'react';

import { useLanguage } from '../i18n/context.js';
import Choice from './Choice.jsx';
import Field from './Field.jsx';
import { HOST_STATES } from './filters.js';

/**
 * A name and a state, for the hosts and the guards; kind says whose texts. Nothing is searched while
 * the admin is still choosing.
 */
export default function SearchFilters({ kind, state, typed, onApply, onClear }) {
  const { t } = useLanguage();
  const [draft, setDraft] = useState(state);
  const [search, setSearch] = useState(typed);
  return (
    <form
      className="filters"
      onSubmit={(event) => {
        event.preventDefault();
        onApply(draft, search.trim());
      }}
    >
      <Field
        label={t('admin.filters.search')}
        maxLength={100}
        autoComplete="off"
        aria-describedby="search-hint"
        value={search}
        onChange={setSearch}
      />
      <p id="search-hint" className="hint">
        {t(`admin.${kind}.searchHint`)}
      </p>
      <Choice
        label={t('admin.hosts.state')}
        any={t('admin.hosts.all')}
        value={draft}
        onChange={setDraft}
        options={HOST_STATES.map((name) => [name, t(`admin.hosts.${name}`)])}
      />
      <div className="actions">
        <button type="submit" className="primary">
          {t(`admin.${kind}.show`)}
        </button>
        <button type="button" onClick={onClear}>
          {t('admin.filters.clear')}
        </button>
      </div>
    </form>
  );
}

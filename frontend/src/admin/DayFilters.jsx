import { useState } from 'react';

import { useLanguage } from '../i18n/context.js';
import Choice from './Choice.jsx';
import { FIRST_DAY, LAST_DAY } from './clock.js';
import Field from './Field.jsx';

/**
 * The filters of the reports and the audit trail: days, some choices ({ name, label, options }),
 * and a search if searchHint is given. As in the register, nothing is asked for before the button
 * is pressed: onApply(filters, search). Give it a new key when the filters change from outside.
 */
export default function DayFilters({
  filters,
  choices,
  searchHint,
  typed = '',
  submit,
  onApply,
  onClear,
}) {
  const { t } = useLanguage();
  const [draft, setDraft] = useState(filters);
  const [search, setSearch] = useState(typed);
  const [open, setOpen] = useState(false); // on a phone only; a wide screen shows them always

  const change = (name) => (value) => setDraft((current) => ({ ...current, [name]: value }));
  const chosen = choices.filter(({ name }) => filters[name]).length;
  const folds = choices.length > 1;

  return (
    <form
      className="filters"
      onSubmit={(event) => {
        event.preventDefault();
        onApply(draft, search.trim());
      }}
    >
      {searchHint && (
        <>
          <Field
            label={t('admin.filters.search')}
            maxLength={100}
            autoComplete="off"
            aria-describedby="search-hint"
            value={search}
            onChange={setSearch}
          />
          <p id="search-hint" className="hint">
            {searchHint}
          </p>
        </>
      )}
      {folds && (
        <button
          type="button"
          className="fold"
          aria-expanded={open}
          aria-controls="more-filters"
          onClick={() => setOpen(!open)}
        >
          {chosen > 0
            ? t('admin.filters.toggleCount', { count: chosen })
            : t('admin.filters.toggle')}
        </button>
      )}
      <div id="more-filters" className={open || !folds ? 'folded open' : 'folded'}>
        {[
          ['from', 'admin.filters.from'],
          ['to', 'admin.filters.to'],
        ].map(([name, label]) => (
          <Field
            key={name}
            label={t(label)}
            type="date"
            required
            min={FIRST_DAY}
            max={LAST_DAY}
            // A closed fold would hide the browser's message.
            onInvalid={() => setOpen(true)}
            value={draft[name]}
            onChange={change(name)}
          />
        ))}
        {choices.map(({ name, label, options }) => (
          <Choice
            key={name}
            label={label}
            any={t('admin.filters.any')}
            value={draft[name]}
            onChange={change(name)}
            options={options}
          />
        ))}
      </div>
      <div className="actions">
        <button type="submit" className="primary">
          {submit}
        </button>
        <button type="button" onClick={onClear}>
          {t('admin.filters.clear')}
        </button>
      </div>
    </form>
  );
}

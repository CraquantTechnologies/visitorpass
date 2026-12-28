import { useState } from 'react';

import { useLanguage } from '../i18n/context.js';
import { FIRST_DAY, LAST_DAY } from './clock.js';
import { useAdmin } from './context.js';
import Field from './Field.jsx';
import { APPROVALS, STATUSES, TYPES } from './filters.js';
import HostFilter from './HostFilter.jsx';

function Choice({ label, value, onChange, any, options }) {
  return (
    <label className="field">
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{any}</option>
        {options.map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * Nothing is searched while the admin is still choosing: onApply(filters, search, host) comes with
 * the button. Give it a new key when the filters change from outside, such as with Back.
 */
export default function Filters({ filters, typed, onApply, onClear }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const [draft, setDraft] = useState(filters);
  const [search, setSearch] = useState(typed.search);
  // After a reload only the host's ID is known.
  const [host, setHost] = useState(
    filters.host && {
      id: filters.host,
      name: typed.host?.id === filters.host ? typed.host.name : t('admin.filters.chosenHost'),
    },
  );
  const [open, setOpen] = useState(false); // on a phone only; a wide screen shows them always

  const change = (name) => (value) => setDraft((current) => ({ ...current, [name]: value }));
  const chosen = ['gate', 'status', 'type', 'host', 'approval'].filter((name) => filters[name]);

  const sites = new Map(choices.sites.map((site) => [site.id, site.name]));
  const gateName = (gate) => {
    const name = filters.site ? gate.name : `${gate.name} (${sites.get(gate.site_id)})`;
    return gate.active ? name : t('admin.filters.inactive', { name });
  };
  const gates = choices.gates.filter((gate) => !filters.site || gate.site_id === filters.site);

  function submit(event) {
    event.preventDefault();
    onApply({ ...draft, host: host ? host.id : '' }, search.trim(), host || null);
  }

  return (
    <form className="filters" onSubmit={submit}>
      <Field
        label={t('admin.filters.search')}
        maxLength={100}
        autoComplete="off"
        aria-describedby="search-hint"
        value={search}
        onChange={setSearch}
      />
      <p id="search-hint" className="hint">
        {t('admin.filters.searchHint')}
      </p>
      <button
        type="button"
        className="fold"
        aria-expanded={open}
        aria-controls="more-filters"
        onClick={() => setOpen(!open)}
      >
        {chosen.length > 0
          ? t('admin.filters.toggleCount', { count: chosen.length })
          : t('admin.filters.toggle')}
      </button>
      <div id="more-filters" className={open ? 'folded open' : 'folded'}>
        {[
          ['from', 'admin.filters.from'],
          ['to', 'admin.filters.to'],
        ].map(([name, label]) => (
          <Field
            key={name}
            label={t(label)}
            type="date"
            required={!draft.allDays}
            disabled={draft.allDays}
            min={FIRST_DAY}
            max={LAST_DAY}
            // A closed fold would hide the browser's message.
            onInvalid={() => setOpen(true)}
            value={draft[name]}
            onChange={change(name)}
          />
        ))}
        <label className="tick">
          <input
            type="checkbox"
            checked={draft.allDays}
            onChange={(event) => change('allDays')(event.target.checked)}
          />
          {t('admin.filters.allDays')}
        </label>
        <Choice
          label={t('admin.filters.gate')}
          any={t('admin.filters.any')}
          value={draft.gate}
          onChange={change('gate')}
          options={gates.map((gate) => [gate.id, gateName(gate)])}
        />
        <Choice
          label={t('admin.filters.status')}
          any={t('admin.filters.any')}
          value={draft.status}
          onChange={change('status')}
          options={STATUSES.map((status) => [status, t(`admin.status.${status}`)])}
        />
        <Choice
          label={t('admin.filters.type')}
          any={t('admin.filters.any')}
          value={draft.type}
          onChange={change('type')}
          options={TYPES.map((type) => [type, t(`details.type.${type}`)])}
        />
        <Choice
          label={t('admin.filters.approval')}
          any={t('admin.filters.any')}
          value={draft.approval}
          onChange={change('approval')}
          options={APPROVALS.map((state) => [state, t(`admin.approval.${state}`)])}
        />
        <HostFilter host={host} onChange={setHost} />
      </div>
      <div className="actions">
        <button type="submit" className="primary">
          {t('admin.filters.apply')}
        </button>
        <button type="button" onClick={onClear}>
          {t('admin.filters.clear')}
        </button>
      </div>
    </form>
  );
}

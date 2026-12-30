import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

import { adminSession } from '../../api/adminSession.js';
import Screen from '../../guard/Screen.jsx';
import { useAction } from '../../guard/useAction.js';
import { useLanguage } from '../../i18n/context.js';
import Choice from '../Choice.jsx';
import { useAdmin } from '../context.js';
import { PHONE_STATES, readGuardFilters, toHostAddress } from '../filters.js';
import Question from '../hosts/Question.jsx';
import { ListStatus, MoreButton, RefreshButton, RowTable, Time } from '../ListParts.jsx';
import Status from '../Status.jsx';
import { useFiltered } from '../usePages.js';
import { phoneOf, siteName } from './guards.js';
import GuardTabs from './GuardTabs.jsx';

const toRequest = ({ site, guard, phones }) => ({
  user_id: guard || undefined,
  site_id: site || undefined,
  revoked: phones ? phones === 'blocked' : undefined,
});

/** The phones that guards signed in on. A phone that several guards use has a row for each. */
export default function Devices({ pages }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const { pathname, search: address } = useLocation();
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const [asking, setAsking] = useState(null); // the row of the phone to block
  const [blocked, setBlocked] = useState(null); // the phone that was blocked last
  const filters = readGuardFilters(new URLSearchParams(address), choices);
  const shown = useFiltered(pages, toRequest(filters), null);

  function apply(changes) {
    const changed = { ...filters, ...changes };
    setAsking(null);
    setBlocked(null);
    if (shown.isSame(toRequest(changed))) shown.refresh();
    else navigate({ pathname, search: toHostAddress(changed) });
  }

  const block = () =>
    run(async () => {
      await adminSession.sendSignedIn(`/admin/devices/${asking.id}/revoke`, { method: 'POST' });
      setBlocked(phoneOf(asking));
      setAsking(null);
      // Other rows can be the same phone.
      pages.forget();
    });

  const who = ({ user_name: name, user_code: code }) => t('admin.devices.who', { name, code });
  return (
    <Screen title={t('admin.guards.devices')} error={error ?? shown.error}>
      <GuardTabs />
      <DeviceFilters
        key={toHostAddress(filters)}
        filters={filters}
        onApply={apply}
        onClear={() =>
          navigate({ pathname, search: toHostAddress({ ...filters, guard: '', phones: '' }) })
        }
      />
      <div className="actions">
        <RefreshButton shown={shown} />
      </div>
      <p role="status">{blocked && t('admin.devices.done', { phone: blocked })}</p>
      {asking && (
        <Question
          key={asking.id}
          text={t('admin.devices.block.ask', { phone: phoneOf(asking), name: who(asking) })}
          yes={t('admin.devices.block.yes')}
          busy={busy}
          danger
          onYes={block}
          onCancel={() => setAsking(null)}
        />
      )}
      <ListStatus shown={shown} empty={t('admin.devices.empty')} />
      {shown.list && (
        <RowTable
          rows={shown.list.rows}
          keyOf={(device) => device.id}
          columns={[
            [t('admin.devices.guard'), who],
            [t('admin.guards.site'), (device) => siteName(t, choices, device.site_id)],
            [
              t('admin.devices.phone'),
              (device) => <span className="secret">{phoneOf(device)}</span>,
            ],
            [t('admin.devices.lastUsed'), (device) => <Time at={device.last_seen_at} />],
            [
              t('admin.devices.state'),
              (device) => (
                <Status of={device.revoked_at ? 'blocked' : 'active'}>
                  {t(device.revoked_at ? 'admin.devices.blocked' : 'admin.devices.open')}
                </Status>
              ),
            ],
            [
              t('admin.devices.block'),
              (device) =>
                !device.revoked_at && (
                  <button
                    type="button"
                    className="danger-text"
                    disabled={busy}
                    aria-label={t('admin.devices.blockOne', { phone: phoneOf(device) })}
                    onClick={() => {
                      setBlocked(null);
                      setAsking(device);
                    }}
                  >
                    {t('admin.devices.block')}
                  </button>
                ),
            ],
          ]}
        />
      )}
      <MoreButton shown={shown} />
    </Screen>
  );
}

/** Nothing is asked for while the admin is still choosing. */
function DeviceFilters({ filters, onApply, onClear }) {
  const { t } = useLanguage();
  const { choices } = useAdmin();
  const [guard, setGuard] = useState(filters.guard);
  const [phones, setPhones] = useState(filters.phones);
  const guards = choices.users.filter(({ role }) => role === 'guard');
  return (
    <form
      className="filters"
      onSubmit={(event) => {
        event.preventDefault();
        onApply({ guard, phones });
      }}
    >
      <Choice
        label={t('admin.devices.guard')}
        any={t('admin.devices.anyGuard')}
        value={guard}
        onChange={setGuard}
        options={guards.map(({ id, name, active }) => [
          id,
          active ? name : t('admin.devices.off', { name }),
        ])}
      />
      <Choice
        label={t('admin.devices.state')}
        any={t('admin.devices.all')}
        value={phones}
        onChange={setPhones}
        options={PHONE_STATES.map((state) => [state, t(`admin.devices.${state}`)])}
      />
      <div className="actions">
        <button type="submit" className="primary">
          {t('admin.devices.show')}
        </button>
        <button type="button" onClick={onClear}>
          {t('admin.filters.clear')}
        </button>
      </div>
    </form>
  );
}

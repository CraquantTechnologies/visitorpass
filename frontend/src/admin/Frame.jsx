import { useMemo, useState } from 'react';
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';

import { adminSession } from '../api/adminSession.js';
import Screen from '../guard/Screen.jsx';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';
import ThemeSwitch from '../theme/ThemeSwitch.jsx';
import Wordmark from '../ui/Wordmark.jsx';
import Audit from './audit/Audit.jsx';
import { clockAt } from './clock.js';
import { AdminContext } from './context.js';
import Dashboard from './dashboard/Dashboard.jsx';
import { readFilters } from './filters.js';
import Devices from './guards/Devices.jsx';
import Guard from './guards/Guard.jsx';
import Guards from './guards/Guards.jsx';
import NewGuard from './guards/NewGuard.jsx';
import Host from './hosts/Host.jsx';
import Hosts from './hosts/Hosts.jsx';
import NewHost from './hosts/NewHost.jsx';
import Reports from './reports/Reports.jsx';
import Settings from './settings/Settings.jsx';
import { useLoad } from './useLoad.js';
import {
  APPROVALS_REPORT,
  DEVICES,
  EVENTS,
  GUARDS,
  HOSTS,
  OVERRIDES_REPORT,
  usePages,
  VISITS,
} from './usePages.js';
import VisitDetail from './visits/VisitDetail.jsx';
import Visits from './visits/Visits.jsx';

const FEW_CODES = 3;
const MENU = [
  ['dashboard', '/admin'],
  ['visits', '/admin/visits'],
  ['hosts', '/admin/hosts'],
  ['guards', '/admin/guards'],
  ['reports', '/admin/reports'],
  ['audit', '/admin/audit'],
  ['settings', '/admin/settings'],
];

// One visit, host or guard, but not a form for a new one or the devices. The first part is its list.
const ONE_OF_A_LIST = /^(\/admin\/(?:visits|hosts|guards))\/(?!(?:new|devices)$)./;

const loadFrame = async () => {
  const [admin, choices] = await Promise.all([
    adminSession.sendSignedIn('/admin/me'),
    adminSession.sendSignedIn('/admin/filters'),
  ]);
  return { admin, choices };
};

/** The signed-in admin area: who is signed in, the menu and the site filter, around a screen. */
export default function Frame({ onSignedOut }) {
  const { t } = useLanguage();
  const navigate = useNavigate();
  // A lost session is handled in AdminArea; the message here is for a network or server fault.
  const { data, error, reload } = useLoad(loadFrame);
  const { busy, run } = useAction();

  const signOut = () =>
    run(async () => {
      const confirmed = await adminSession.signOut();
      // The next person to sign in here starts afresh, not at this admin's visit.
      navigate('/admin', { replace: true });
      onSignedOut(confirmed ? null : 'signout_unconfirmed');
    });
  const signOutButton = (
    <button type="button" disabled={busy} onClick={signOut}>
      {t('common.signOut')}
    </button>
  );

  if (data) return <SignedIn {...data} onChoicesChanged={reload} signOutButton={signOutButton} />;
  return (
    <Screen title={t('admin.home.title')} error={error}>
      {error ? (
        <button type="button" className="primary" onClick={reload}>
          {t('common.retry')}
        </button>
      ) : (
        <p>{t('common.wait')}</p>
      )}
      {signOutButton}
    </Screen>
  );
}

function SignedIn({ admin, choices, onChoicesChanged, signOutButton }) {
  const { t } = useLanguage();
  const location = useLocation();
  const navigate = useNavigate();
  const context = useMemo(
    () => ({ choices, clock: clockAt(choices.utc_offset_minutes) }),
    [choices],
  );
  // Kept here while a visit is open. In memory only: a search can be a name or a mobile.
  const register = usePages(VISITS);
  const approvals = usePages(APPROVALS_REPORT);
  const overrides = usePages(OVERRIDES_REPORT);
  const events = usePages(EVENTS);
  const hosts = usePages(HOSTS);
  const guards = usePages(GUARDS);
  const devices = usePages(DEVICES);
  const [typed, setTyped] = useState({ search: '', host: null });
  const [typedAudit, setTypedAudit] = useState('');
  const [typedHosts, setTypedHosts] = useState('');
  const [typedGuards, setTypedGuards] = useState('');
  // The temporary PIN of a guard who was just added, on its way to their page: { id, pin }.
  const [newPin, setNewPin] = useState(null);
  const [openedId, setOpenedId] = useState(null);

  const filters = readFilters(new URLSearchParams(location.search), choices, context.clock);

  function guardSaved() {
    guards.forget();
    devices.forget();
    // The device filter names the guards.
    onChoicesChanged();
  }

  function pickSite(site) {
    // The screen and its other filters stay. A gate and a guard belong to one
    // site, and so does a visit; an opened host may belong to another one too.
    const params = new URLSearchParams(location.search);
    params.delete('gate');
    params.delete('guard');
    if (site) params.set('site', site);
    else params.delete('site');
    const pathname = ONE_OF_A_LIST.exec(location.pathname)?.[1] ?? location.pathname;
    navigate({ pathname, search: String(params) });
  }

  return (
    <AdminContext.Provider value={context}>
      <div className="admin">
        <header className="admin-bar">
          <div className="admin-top">
            <Wordmark />
            <p className="who">
              {t('admin.home.signedIn', { name: admin.name, client: admin.tenant_name })}
            </p>
          </div>
          <nav aria-label={t('admin.nav.label')}>
            {MENU.map(([name, pathname]) => (
              <NavLink
                key={name}
                end={name === 'dashboard'}
                to={{ pathname, search: filters.site ? `site=${filters.site}` : '' }}
              >
                {t(`admin.nav.${name}`)}
              </NavLink>
            ))}
          </nav>
          <div className="admin-tools">
            <label className="field">
              {t('admin.filters.site')}
              <select value={filters.site} onChange={(event) => pickSite(event.target.value)}>
                <option value="">{t('admin.filters.allSites')}</option>
                {choices.sites.map((site) => (
                  <option key={site.id} value={site.id}>
                    {site.active ? site.name : t('admin.filters.inactive', { name: site.name })}
                  </option>
                ))}
              </select>
            </label>
            <ThemeSwitch />
            {signOutButton}
          </div>
        </header>
        {admin.recovery_codes_left <= FEW_CODES && (
          <p className="notice">{t('admin.home.fewCodes', { count: admin.recovery_codes_left })}</p>
        )}
        <Routes>
          {/* A new screen for every site, so no number of another one stays. */}
          <Route index element={<Dashboard key={filters.site} site={filters.site} />} />
          <Route
            path="visits"
            element={
              <Visits
                filters={filters}
                register={register}
                typed={typed}
                onTyped={setTyped}
                openedId={openedId}
                onOpen={setOpenedId}
              />
            }
          />
          <Route path="visits/:id" element={<OneVisit onClosed={register.forget} />} />
          <Route
            path="hosts"
            element={<Hosts pages={hosts} typed={typedHosts} onTyped={setTypedHosts} />}
          />
          <Route
            path="hosts/new"
            element={<NewHost site={filters.site} onSaved={hosts.forget} />}
          />
          <Route path="hosts/:id" element={<OneHost onSaved={hosts.forget} />} />
          <Route
            path="guards"
            element={<Guards pages={guards} typed={typedGuards} onTyped={setTypedGuards} />}
          />
          <Route path="guards/devices" element={<Devices pages={devices} />} />
          <Route
            path="guards/new"
            element={<NewGuard site={filters.site} onSaved={guardSaved} onPin={setNewPin} />}
          />
          <Route
            path="guards/:id"
            element={<OneGuard newPin={newPin} onPin={setNewPin} onSaved={guardSaved} />}
          />
          <Route
            path="reports"
            element={
              <Navigate
                to={{ pathname: '/admin/reports/approvals', search: location.search }}
                replace
              />
            }
          />
          <Route
            path="reports/approvals"
            element={<Reports key="approvals" kind="approvals" pages={approvals} />}
          />
          <Route
            path="reports/overrides"
            element={<Reports key="overrides" kind="overrides" pages={overrides} />}
          />
          <Route
            path="audit"
            element={<Audit pages={events} typed={typedAudit} onTyped={setTypedAudit} />}
          />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
      </div>
    </AdminContext.Provider>
  );
}

/** A new screen for every visit, so nothing of the last one stays. */
function OneVisit({ onClosed }) {
  const { id } = useParams();
  return <VisitDetail key={id} id={id} onClosed={onClosed} />;
}

function OneHost({ onSaved }) {
  const { id } = useParams();
  return <Host key={id} id={id} onSaved={onSaved} />;
}

function OneGuard(props) {
  const { id } = useParams();
  return <Guard key={id} id={id} {...props} />;
}

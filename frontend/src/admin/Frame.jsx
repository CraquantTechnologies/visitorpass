import { useMemo, useState } from 'react';
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom';

import { adminSession } from '../api/adminSession.js';
import Screen from '../guard/Screen.jsx';
import { useAction } from '../guard/useAction.js';
import { useLanguage } from '../i18n/context.js';
import Audit from './audit/Audit.jsx';
import { clockAt } from './clock.js';
import { AdminContext } from './context.js';
import Dashboard from './dashboard/Dashboard.jsx';
import { readFilters } from './filters.js';
import Reports from './reports/Reports.jsx';
import { useLoad } from './useLoad.js';
import { APPROVALS_REPORT, EVENTS, OVERRIDES_REPORT, usePages, VISITS } from './usePages.js';
import VisitDetail from './visits/VisitDetail.jsx';
import Visits from './visits/Visits.jsx';

const FEW_CODES = 3;
const MENU = [
  ['dashboard', '/admin'],
  ['visits', '/admin/visits'],
  ['reports', '/admin/reports'],
  ['audit', '/admin/audit'],
];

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

  if (data) return <SignedIn {...data} signOutButton={signOutButton} />;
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

function SignedIn({ admin, choices, signOutButton }) {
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
  const [typed, setTyped] = useState({ search: '', host: null });
  const [typedAudit, setTypedAudit] = useState('');
  const [openedId, setOpenedId] = useState(null);

  const filters = readFilters(new URLSearchParams(location.search), choices, context.clock);

  function pickSite(site) {
    // The screen and its other filters stay. A gate belongs to one site, and so does a visit.
    const params = new URLSearchParams(location.search);
    params.delete('gate');
    if (site) params.set('site', site);
    else params.delete('site');
    const onVisit = location.pathname.startsWith('/admin/visits/');
    const pathname = onVisit ? '/admin/visits' : location.pathname;
    navigate({ pathname, search: String(params) });
  }

  return (
    <AdminContext.Provider value={context}>
      <div className="admin">
        <header className="admin-bar">
          <p className="who">
            {t('admin.home.signedIn', { name: admin.name, client: admin.tenant_name })}
          </p>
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
          {signOutButton}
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
          <Route path="visits/:id" element={<OneVisit />} />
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
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
      </div>
    </AdminContext.Provider>
  );
}

/** A new screen for every visit, so nothing of the last one stays. */
function OneVisit() {
  const { id } = useParams();
  return <VisitDetail key={id} id={id} />;
}

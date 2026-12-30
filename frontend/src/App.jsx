import { Navigate, Route, Routes } from 'react-router-dom';

import AdminArea from './admin/AdminArea.jsx';
import GuardArea from './guard/GuardArea.jsx';
import HostLink from './hostlink/HostLink.jsx';
import LanguageSwitch from './i18n/LanguageSwitch.jsx';
import ThemeSwitch from './theme/ThemeSwitch.jsx';
import Wordmark from './ui/Wordmark.jsx';

export default function App() {
  return (
    <>
      {/* The guard and admin areas have headers of their own. */}
      <Routes>
        <Route path="/guard/*" element={null} />
        <Route path="/admin/*" element={null} />
        <Route
          path="*"
          element={
            <div className="top-bar">
              <Wordmark />
              <ThemeSwitch compact />
              <LanguageSwitch />
            </div>
          }
        />
      </Routes>
      <Routes>
        <Route path="/guard/*" element={<GuardArea />} />
        <Route path="/admin/*" element={<AdminArea />} />
        <Route
          path="/a/*"
          element={
            <div className="host-page">
              <HostLink />
            </div>
          }
        />
        <Route path="*" element={<Navigate to="/guard" replace />} />
      </Routes>
    </>
  );
}

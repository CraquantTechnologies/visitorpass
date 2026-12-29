import { Navigate, Route, Routes } from 'react-router-dom';

import AdminArea from './admin/AdminArea.jsx';
import GuardArea from './guard/GuardArea.jsx';
import HostLink from './hostlink/HostLink.jsx';
import LanguageSwitch from './i18n/LanguageSwitch.jsx';
import ThemeSwitch from './theme/ThemeSwitch.jsx';

export default function App() {
  return (
    <>
      {/* The admin area is in English only for now, and has the theme in its own header. */}
      <Routes>
        <Route path="/admin/*" element={null} />
        <Route
          path="*"
          element={
            <div className="top-bar">
              <ThemeSwitch compact />
              <LanguageSwitch />
            </div>
          }
        />
      </Routes>
      <Routes>
        <Route path="/guard/*" element={<GuardArea />} />
        <Route path="/admin/*" element={<AdminArea />} />
        <Route path="/a/*" element={<HostLink />} />
        <Route path="*" element={<Navigate to="/guard" replace />} />
      </Routes>
    </>
  );
}

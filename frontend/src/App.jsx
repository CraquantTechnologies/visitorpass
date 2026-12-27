import { Navigate, Route, Routes } from 'react-router-dom';

import AdminArea from './admin/AdminArea.jsx';
import GuardArea from './guard/GuardArea.jsx';
import HostLink from './hostlink/HostLink.jsx';
import LanguageSwitch from './i18n/LanguageSwitch.jsx';

export default function App() {
  return (
    <>
      {/* The admin area is in English only for now. */}
      <Routes>
        <Route path="/admin/*" element={null} />
        <Route path="*" element={<LanguageSwitch />} />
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

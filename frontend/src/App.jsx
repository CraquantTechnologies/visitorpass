import { Navigate, Route, Routes } from 'react-router-dom';

import AdminArea from './areas/AdminArea.jsx';
import GuardArea from './guard/GuardArea.jsx';
import HostLink from './hostlink/HostLink.jsx';
import LanguageSwitch from './i18n/LanguageSwitch.jsx';

export default function App() {
  return (
    <>
      <LanguageSwitch />
      <Routes>
        <Route path="/guard/*" element={<GuardArea />} />
        <Route path="/admin/*" element={<AdminArea />} />
        <Route path="/a/*" element={<HostLink />} />
        <Route path="*" element={<Navigate to="/guard" replace />} />
      </Routes>
    </>
  );
}

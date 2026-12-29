import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';

import App from './App.jsx';
import { LanguageProvider } from './i18n/LanguageProvider.jsx';
import { savedTheme, showTheme } from './theme/theme.js';
import './theme/tokens.css';
import './styles.css';

showTheme(savedTheme());

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <LanguageProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </LanguageProvider>
  </StrictMode>,
);

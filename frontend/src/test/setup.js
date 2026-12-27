import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

import { adminSession } from '../api/adminSession.js';
import { clearTokens } from '../api/session.js';

afterEach(() => {
  cleanup();
  clearTokens();
  adminSession.clearTokens();
  localStorage.clear();
  sessionStorage.clear();
});

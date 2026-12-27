// The admin's session (docs/decisions/0013). It is apart from a guard's in the same browser, and
// in sessionStorage, so closing the tab ends it on this computer.
import { createSession } from './session.js';

export const adminSession = createSession({
  storage: () => sessionStorage,
  storageKey: 'visitorpass.admin.refresh_token',
  refreshPath: '/admin/auth/refresh',
  logoutPath: '/admin/auth/logout',
  lockName: 'visitorpass.admin.refresh',
});

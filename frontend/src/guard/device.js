// What the app remembers about this phone. Nothing here is secret, and signing out keeps it.
const DEVICE_KEY = 'visitorpass.device_id';
const TENANT_KEY = 'visitorpass.tenant_code';

/** Made once per install; the server ties sign-ins to it (docs/decisions/0007). */
export function deviceId() {
  let id = localStorage.getItem(DEVICE_KEY);
  if (id === null) {
    id = crypto.randomUUID();
    localStorage.setItem(DEVICE_KEY, id);
  }
  return id;
}

export function savedTenantCode() {
  return localStorage.getItem(TENANT_KEY) ?? '';
}

export function saveTenantCode(code) {
  localStorage.setItem(TENANT_KEY, code);
}

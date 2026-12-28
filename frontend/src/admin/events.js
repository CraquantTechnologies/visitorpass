// The audit trail in words. A test compares these lists with the backend's source.
export const ACTIONS = [
  'visit.created',
  'visit.checked_in',
  'visit.checked_out',
  'visit.force_out',
  'visit.viewed',
  'photo.viewed',
  'approval.link_sent',
  'approval.link_resent',
  'approval.approved_by_host',
  'approval.approved_for_later',
  'approval.rejected_by_host',
  'approval.expired',
  'otp.sent',
  'otp.verified',
  'otp.failed',
  'otp.override',
  'shift.started',
  'shift.ended',
  'auth.login',
  'auth.login_failed',
  'auth.lockout',
  'auth.logout',
  'auth.pin_changed',
  'auth.pin_reset',
  'auth.backup_code_issued',
  'auth.password_changed',
  'auth.password_reset',
  'auth.totp_enrolled',
  'auth.totp_reset',
  'auth.recovery_code_used',
  'device.revoked',
  'export.csv',
  'audit.verified',
  'settings.changed',
  'host.created',
  'host.updated',
  'host.disabled',
  'user.created',
  'user.updated',
  'user.enabled',
  'user.disabled',
  'tenant.created',
  'site.created',
  'gate.created',
];

export const ENTITIES = [
  'visit',
  'shift',
  'host',
  'user',
  'otp_challenge',
  'backup_code',
  'guard_device',
  'visit_register',
  'audit_trail',
  'tenant',
  'site',
  'gate',
];

export const ACTORS = ['guard', 'admin', 'host_link', 'system'];

/** The text of a code, or the code itself if it is newer than this app. */
export function named(t, prefix, code) {
  const key = `${prefix}.${code}`;
  const text = t(key);
  return text === key ? code : text;
}

export function whatHappened(t, { action, payload }) {
  if (action === 'photo.viewed' && payload.photo) {
    return named(t, 'admin.event.photo.viewed', payload.photo);
  }
  return named(t, 'admin.event', action);
}

export function whoActed(t, { actor_name: name, actor_type: type }) {
  const role = named(t, 'admin.actor', type);
  return name ? `${name} (${role})` : role;
}

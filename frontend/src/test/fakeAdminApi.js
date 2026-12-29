import { fakeRegister } from './fakeAdminData.js';

export const ADMIN = {
  tenant: 'acme',
  login: 'boss',
  temporary: 'K7M2-9QXD-4FHJ-PRST',
  password: 'correct horse battery',
  code: '402817',
  secret: 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ',
  recoveryCodes: Array.from({ length: 10 }, (_, i) => `RCVR-CD${i}X-9Z`),
};
export const ADMIN_REFRESH_KEY = 'visitorpass.admin.refresh_token';

/**
 * The admin's part of fakeApi.js. It keeps the order of the steps: a temporary password, then the
 * authenticator, which is on only after finish, and a session of its own beside the guard's.
 */
export function fakeAdminApi({ newToken, json, problem }) {
  const admin = {
    password: ADMIN.password,
    mustChange: false,
    enrolled: true,
    recoveryCodes: [...ADMIN.recoveryCodes],
    session: null, // { access, refresh }
    pending: null, // { token, setUp, checked }: the newest pending token and what it may do
    /** Before the first sign-in. */
    fresh: () => {
      Object.assign(admin, { password: ADMIN.temporary, mustChange: true, enrolled: false });
      admin.recoveryCodes = [];
    },
    /** A session as if the admin had signed in earlier in this tab. */
    resume: () => sessionStorage.setItem(ADMIN_REFRESH_KEY, issue().refresh_token),
    reply: (path, body, token, query, method, headers) => {
      if (open[path]) return open[path](body);
      if (steps[path]) {
        if (body.pending_token !== admin.pending?.token) {
          return problem(401, 'pending_token_expired');
        }
        return steps[path](body);
      }
      if (!token || token !== admin.session?.access) return problem(401, 'not_authenticated');
      return signedIn[path]?.() ?? register(path, body, query, method, headers);
    },
  };

  function issue() {
    admin.session = { access: newToken('admin-access'), refresh: newToken('admin-refresh') };
    return {
      access_token: admin.session.access,
      refresh_token: admin.session.refresh,
      token_type: 'bearer',
      session_ends_at: '2026-12-26T18:00:00Z',
    };
  }

  function pending(changes = {}) {
    admin.pending = { token: newToken('admin-pending'), ...changes };
    return admin.pending.token;
  }

  const next = () => {
    if (admin.mustChange) return 'set_password';
    return admin.enrolled ? 'code' : 'set_up_totp';
  };
  const goOn = () => json({ pending_token: pending(), next: next() });

  const open = {
    '/admin/auth/login': (body) => {
      const known = body.tenant_code === ADMIN.tenant && body.user_code === ADMIN.login;
      if (!known || body.password !== admin.password) return problem(401, 'invalid_credentials');
      return goOn();
    },
    '/admin/auth/refresh': (body) => {
      if (admin.session?.refresh !== body.refresh_token) return problem(401, 'session_ended');
      return json(issue());
    },
  };

  const at = (step, reply) => (body) => (next() === step ? reply(body) : problem(409, 'wrong_step'));
  const steps = {
    '/admin/auth/password': at('set_password', ({ new_password: password }) => {
      if (password.length < 12) return problem(400, 'password_too_weak', { reason: 'too_short' });
      if (password === admin.password) return problem(400, 'password_unchanged');
      Object.assign(admin, { password, mustChange: false });
      return goOn();
    }),
    '/admin/auth/totp/start': at('set_up_totp', () =>
      json({
        pending_token: pending({ setUp: true }),
        secret: ADMIN.secret,
        otpauth_uri: `otpauth://totp/VisitorPass:boss%40acme?secret=${ADMIN.secret}`,
      }),
    ),
    '/admin/auth/totp/confirm': at('set_up_totp', ({ code }) => {
      if (!admin.pending.setUp) return problem(409, 'wrong_step');
      if (code !== ADMIN.code) return problem(401, 'totp_invalid');
      const recovery_codes = ADMIN.recoveryCodes;
      return json({ pending_token: pending({ checked: true }), recovery_codes });
    }),
    '/admin/auth/totp/finish': at('set_up_totp', () => {
      if (!admin.pending.checked) return problem(409, 'wrong_step');
      Object.assign(admin, { enrolled: true, recoveryCodes: [...ADMIN.recoveryCodes] });
      return json(issue());
    }),
    '/admin/auth/verify': at('code', ({ code, recovery_code }) => {
      if (recovery_code !== undefined) {
        if (!admin.recoveryCodes.includes(recovery_code)) {
          return problem(401, 'recovery_code_invalid');
        }
        admin.recoveryCodes = admin.recoveryCodes.filter((one) => one !== recovery_code);
      } else if (code !== ADMIN.code) return problem(401, 'totp_invalid');
      return json(issue());
    }),
  };

  const signedIn = {
    '/admin/me': () =>
      json({
        name: 'Asha Rao',
        user_code: ADMIN.login,
        tenant_name: 'Acme Forgings',
        session_ends_at: '2026-12-26T18:00:00Z',
        recovery_codes_left: admin.recoveryCodes.length,
      }),
    '/admin/auth/logout': () => {
      admin.session = null;
      return new Response(null, { status: 204 });
    },
  };

  const register = fakeRegister(admin, { json, problem });

  return admin;
}

import { send } from '../api/client.js';
import { useAction } from '../guard/useAction.js';

// After these the pending token is of no use, so the admin starts again at the password.
const RESTART = new Set([
  'pending_token_expired',
  'wrong_step',
  'account_locked',
  'account_blocked',
  'temporary_password_expired',
]);

/** One step of signing in. post(step, body, onReply, onError) sends the pending token along. */
export function useStep(pendingToken, onRestart) {
  const { run, ...action } = useAction();

  const post = (step, body, onReply, onError) =>
    run(
      async () => {
        const sent = { pending_token: pendingToken, ...body };
        onReply(await send(`/admin/auth/${step}`, { method: 'POST', body: sent }));
      },
      (code, caught) => {
        if (RESTART.has(code)) {
          onRestart(code);
          return true;
        }
        return onError?.(code, caught);
      },
    );

  return { ...action, post };
}

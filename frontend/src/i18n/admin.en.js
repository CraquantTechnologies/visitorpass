// The texts of the admin area, in English only for now. en.js and hi.js both take them from here.
export default {
  'admin.signIn.title': 'Admin sign-in',
  'admin.signIn.tenantCode': 'Company code',
  'admin.signIn.login': 'Login',
  'admin.signIn.password': 'Password',
  'admin.signIn.submit': 'Next',
  'admin.signIn.lockHint': 'After 5 wrong tries an account is locked for 15 minutes.',

  'admin.password.title': 'Choose your password',
  'admin.password.help':
    'You signed in with a temporary password. Choose your own: at least 12 characters. A few words in a row are easy to remember.',
  'admin.password.new': 'New password',
  'admin.password.repeat': 'New password again',
  'admin.password.submit': 'Save password',

  'admin.setUp.title': 'Set up your authenticator',
  'admin.setUp.help':
    'You need an authenticator app on your phone, such as Google Authenticator or Microsoft Authenticator. It shows a new 6-digit code every 30 seconds.',
  'admin.setUp.start': 'I have the app',
  'admin.setUp.scan': 'In the app, add an account and scan this QR code.',
  'admin.setUp.qr': 'QR code for the authenticator app',
  'admin.setUp.secretHelp':
    'If you cannot scan it, choose to enter a setup key in the app. Account: {account}. Type: time-based.',
  'admin.setUp.secret': 'Setup key',
  'admin.setUp.link': 'Or open this link on the phone that has the app:',
  'admin.setUp.code': 'Code from the app (6 digits)',
  'admin.setUp.submit': 'Check the code',

  'admin.recovery.title': 'Save your recovery codes',
  'admin.recovery.help':
    'If you lose your phone, each of these codes signs you in once. They are shown only now. Keep them on paper or in a password manager, not on the same phone.',
  'admin.recovery.copy': 'Copy the codes',
  'admin.recovery.copied': 'Copied.',
  'admin.recovery.copyFailed': 'This browser did not copy them. Write them down instead.',
  'admin.recovery.saved': 'I saved them',

  'admin.code.title': 'Enter your code',
  'admin.code.help': 'Open your authenticator app and enter the code for VisitorPass.',
  'admin.code.label': 'Code (6 digits)',
  'admin.code.recoveryHelp': 'Enter one of the recovery codes you saved. Each works once.',
  'admin.code.recoveryLabel': 'Recovery code',
  'admin.code.useRecovery': 'Use a recovery code instead',
  'admin.code.useApp': 'Use the authenticator app instead',
  'admin.code.submit': 'Sign in',

  'admin.home.title': 'Admin',
  'admin.home.signedIn': '{name}, {client}',
  'admin.home.placeholder': 'You are signed in. The dashboard comes in the next version.',
  'admin.home.fewCodes':
    'Recovery codes left: {count}. Ask VisitorPass support to reset your authenticator before they run out.',

  // The same codes as error.*, in words for an admin.
  'admin.error.invalid_credentials': 'Wrong company code, login or password.',
  'admin.error.account_locked': 'Too many wrong tries. This account is locked for 15 minutes.',
  'admin.error.account_blocked':
    'Too many wrong codes. This account is blocked. Ask VisitorPass support for a new password.',
  'admin.error.temporary_password_expired':
    'This temporary password is too old. Ask VisitorPass support for a new one.',
  'admin.error.pending_token_expired': 'That took too long. Please sign in again.',
  'admin.error.wrong_step': 'This step is already done or was started again. Please sign in again.',
  'admin.error.totp_invalid':
    'This code is wrong or already used. Wait for the next one, and check that the time on your phone is set automatically.',
  'admin.error.password_too_short': 'Use at least 12 characters.',
  'admin.error.password_too_long': 'Use at most 128 characters.',
  'admin.error.password_contains_name':
    'Leave out your login, the company code and "VisitorPass".',
  'admin.error.password_too_simple': 'This is too easy to guess. Choose something less regular.',
  'admin.error.password_mismatch': 'The two passwords are not the same. Enter both again.',
  'admin.error.signout_unconfirmed':
    'You are signed out here, but the server could not be reached. The session there ends by itself after 30 minutes.',
};

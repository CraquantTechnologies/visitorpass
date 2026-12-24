// Every text the user sees, in English. Keep the same keys in hi.js.
export default {
  'language.label': 'Language',
  'language.en': 'English',
  'language.hi': 'हिन्दी',

  'admin.title': 'Admin',

  'common.back': 'Back',
  'common.next': 'Next',
  'common.retry': 'Try again',
  'common.signOut': 'Sign out',
  'common.wait': 'Please wait…',

  'pin.entered': '{count} of {total} digits entered',
  'pin.clear': 'Clear',
  'pin.delete': 'Delete',

  'signIn.title': 'Guard sign-in',
  'signIn.tenantCode': 'Company code',
  'signIn.userCode': 'User code',
  'signIn.pin': 'PIN (6 digits)',
  'signIn.submit': 'Sign in',
  'signIn.needsNetwork': 'Sign-in needs an internet connection.',

  'code.otpTitle': 'Enter OTP',
  'code.otpHelp': 'We sent a 6-digit OTP to your registered mobile.',
  'code.otpLabel': 'OTP',
  'code.useBackup': 'Use a backup code instead',
  'code.backupTitle': 'Enter backup code',
  'code.backupHelp': 'Ask an admin for a backup code. It works once.',
  'code.backupLabel': 'Backup code',
  'code.useOtp': 'Use OTP instead',
  'code.submit': 'Continue',
  'code.newCodeHint': 'Need a new OTP? Go back and enter your PIN again.',

  'changePin.title': 'Change your PIN',
  'changePin.help': 'Your PIN is temporary. Choose a new one to continue.',
  'changePin.current': 'Current PIN',
  'changePin.next': 'New PIN',
  'changePin.repeat': 'New PIN again',
  'changePin.submit': 'Save new PIN',

  'loading.title': 'Opening VisitorPass',

  'gates.title': 'Pick your gate',
  'gates.none': 'No gate is set up for your site. Ask an admin.',

  'home.title': 'You are on shift',
  'home.guard': 'Guard',
  'home.gate': 'Gate',
  'home.shiftStart': 'Shift started',
  'home.endShift': 'End shift and sign out',

  // Codes from the backend
  'error.account_locked':
    'This account is locked. Try again in 15 minutes or ask an admin.',
  'error.backup_code_invalid': 'This backup code is wrong, used or too old.',
  'error.device_not_found': 'This device was not found.',
  'error.device_revoked': 'This phone is blocked. Ask an admin.',
  'error.forbidden': 'You are not allowed to do this.',
  'error.gate_not_found': 'This gate is not available. Pick another gate.',
  'error.invalid_credentials': 'Wrong company code, user code or PIN.',
  'error.no_open_shift': 'No shift is open.',
  'error.not_authenticated': 'Your session has ended. Please sign in again.',
  'error.otp_expired': 'This OTP is too old. Go back and enter your PIN to get a new one.',
  'error.otp_invalid': 'Wrong OTP. Check it and try again.',
  'error.otp_rate_limited':
    'Too many OTPs were sent, so no new one was sent. Use a backup code or try again in an hour.',
  'error.otp_too_many_attempts':
    'Too many wrong tries. Go back and enter your PIN to get a new OTP.',
  'error.pending_token_expired': 'That took too long. Please enter your PIN again.',
  'error.pin_change_required': 'You must change your PIN first.',
  'error.pin_unchanged': 'The new PIN must be different from the current PIN.',
  'error.session_ended': 'Your session has ended. Please sign in again.',
  'error.shift_already_open': 'You already have an open shift at another gate.',
  'error.sms_unavailable': 'The OTP could not be sent. Use a backup code, or go back and try again.',
  'error.user_not_found': 'This user was not found.',
  'error.validation_error': 'Something is not filled in correctly. Check it and try again.',

  // Codes from visitor entry
  'error.country_code_not_allowed': 'Numbers from this country are not accepted here.',
  'error.host_not_found': 'This host is not available. Pick another host, or leave it empty.',
  'error.idempotency_key_expired':
    'This entry was already sent more than a day ago. Start a new entry.',
  'error.idempotency_key_reused':
    'This entry was already sent with other details. Start a new entry.',
  'error.mobile_invalid': 'This mobile number is not correct. Check it and try again.',
  'error.otp_not_required': 'An OTP is not needed now. Continue without it.',
  'error.otp_required': 'The visitor must enter an OTP first.',
  'error.otp_token_invalid':
    'The OTP check is too old, already used or for another number. Send a new OTP.',
  'error.override_too_early': 'Send the OTP again or wait a minute before you continue without it.',
  'error.photo_invalid': 'This photo is too old or already used. Take a new photo.',
  'error.photo_too_large': 'The photo is too large. Take it again.',
  'error.photo_type_invalid': 'This is not a JPEG photo. Take a new photo.',
  'error.visitor_not_found': 'This visitor was not found. Add them as a new person.',
  'error.visitor_otp_expired': 'This OTP is too old. Send a new one.',
  'error.visitor_otp_invalid': 'Wrong OTP. Ask the visitor to check it and try again.',
  'error.visitor_otp_rate_limited':
    'Too many OTPs were sent, so no new one was sent. Try again in an hour.',
  'error.visitor_otp_too_many_attempts': 'Too many wrong tries. Send a new OTP.',
  'error.visitor_sms_unavailable': 'The OTP could not be sent. Try again.',

  // Found by the app itself
  'error.current_pin_wrong': 'The current PIN is wrong.',
  'error.network_error': 'No network. Check the internet connection and try again.',
  'error.pin_mismatch': 'The two new PINs do not match. Enter the new PIN again.',
  'error.signout_unconfirmed':
    'You are signed out on this phone, but the server could not be reached. Your shift stays open until your next sign-in.',
  'error.unknown': 'Something went wrong. Please try again.',
};

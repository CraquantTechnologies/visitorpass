// Hindi in Devanagari with everyday English words (docs/decisions/0002). Same keys as en.js.
export default {
  'language.label': 'भाषा',
  'language.en': 'English',
  'language.hi': 'हिन्दी',

  'admin.title': 'एडमिन',

  'common.back': 'वापस',
  'common.next': 'आगे',
  'common.retry': 'फिर से कोशिश करें',
  'common.signOut': 'साइन आउट',
  'common.wait': 'कृपया रुकें…',

  'pin.entered': '{total} में से {count} अंक डाले गए',
  'pin.clear': 'साफ़ करें',
  'pin.delete': 'मिटाएँ',

  'signIn.title': 'गार्ड साइन-इन',
  'signIn.tenantCode': 'कंपनी कोड',
  'signIn.userCode': 'यूज़र कोड',
  'signIn.pin': 'PIN (6 अंक)',
  'signIn.submit': 'साइन इन करें',
  'signIn.needsNetwork': 'साइन-इन के लिए इंटरनेट ज़रूरी है।',

  'code.otpTitle': 'OTP डालें',
  'code.otpHelp': 'आपके रजिस्टर्ड मोबाइल पर 6 अंकों का OTP भेजा गया है।',
  'code.otpLabel': 'OTP',
  'code.useBackup': 'इसकी जगह बैकअप कोड डालें',
  'code.backupTitle': 'बैकअप कोड डालें',
  'code.backupHelp': 'एडमिन से बैकअप कोड लें। यह एक ही बार चलता है।',
  'code.backupLabel': 'बैकअप कोड',
  'code.useOtp': 'इसकी जगह OTP डालें',
  'code.submit': 'आगे बढ़ें',
  'code.newCodeHint': 'नया OTP चाहिए? वापस जाएँ और अपना PIN फिर से डालें।',

  'changePin.title': 'अपना PIN बदलें',
  'changePin.help': 'आपका PIN टेम्पररी है। आगे बढ़ने के लिए नया PIN चुनें।',
  'changePin.current': 'अभी का PIN',
  'changePin.next': 'नया PIN',
  'changePin.repeat': 'नया PIN दोबारा',
  'changePin.submit': 'नया PIN सेव करें',

  'loading.title': 'VisitorPass खुल रहा है',

  'gates.title': 'अपना गेट चुनें',
  'gates.none': 'आपकी साइट पर कोई गेट सेट नहीं है। एडमिन से बात करें।',

  'home.title': 'आपकी शिफ़्ट चालू है',
  'home.guard': 'गार्ड',
  'home.gate': 'गेट',
  'home.shiftStart': 'शिफ़्ट शुरू हुई',
  'home.endShift': 'शिफ़्ट ख़त्म करें और साइन आउट करें',

  // Codes from the backend
  'error.account_locked':
    'यह अकाउंट लॉक है। 15 मिनट बाद कोशिश करें या एडमिन से बात करें।',
  'error.backup_code_invalid': 'यह बैकअप कोड ग़लत है, इस्तेमाल हो चुका है या पुराना है।',
  'error.device_not_found': 'यह डिवाइस नहीं मिला।',
  'error.device_revoked': 'यह फ़ोन ब्लॉक है। एडमिन से बात करें।',
  'error.forbidden': 'आपको इसकी परमिशन नहीं है।',
  'error.gate_not_found': 'यह गेट उपलब्ध नहीं है। दूसरा गेट चुनें।',
  'error.invalid_credentials': 'कंपनी कोड, यूज़र कोड या PIN ग़लत है।',
  'error.no_open_shift': 'कोई शिफ़्ट चालू नहीं है।',
  'error.not_authenticated': 'आपका सेशन ख़त्म हो गया है। फिर से साइन इन करें।',
  'error.otp_expired': 'यह OTP पुराना हो गया है। नए OTP के लिए वापस जाएँ और अपना PIN डालें।',
  'error.otp_invalid': 'OTP ग़लत है। देखकर फिर से डालें।',
  'error.otp_rate_limited':
    'बहुत सारे OTP भेजे जा चुके हैं, इसलिए नया OTP नहीं भेजा गया। बैकअप कोड डालें या एक घंटे बाद कोशिश करें।',
  'error.otp_too_many_attempts':
    'कई बार ग़लत OTP डाला गया। नए OTP के लिए वापस जाएँ और अपना PIN डालें।',
  'error.pending_token_expired': 'बहुत देर हो गई। अपना PIN फिर से डालें।',
  'error.pin_change_required': 'पहले अपना PIN बदलें।',
  'error.pin_unchanged': 'नया PIN अभी के PIN से अलग होना चाहिए।',
  'error.session_ended': 'आपका सेशन ख़त्म हो गया है। फिर से साइन इन करें।',
  'error.shift_already_open': 'दूसरे गेट पर आपकी शिफ़्ट पहले से चालू है।',
  'error.sms_unavailable': 'OTP नहीं भेजा जा सका। बैकअप कोड डालें, या वापस जाकर फिर से कोशिश करें।',
  'error.user_not_found': 'यह यूज़र नहीं मिला।',
  'error.validation_error': 'कुछ जानकारी सही नहीं भरी है। देखकर फिर से कोशिश करें।',

  // Found by the app itself
  'error.current_pin_wrong': 'अभी का PIN ग़लत है।',
  'error.network_error': 'नेटवर्क नहीं है। इंटरनेट कनेक्शन देखें और फिर से कोशिश करें।',
  'error.pin_mismatch': 'दोनों नए PIN एक जैसे नहीं हैं। नया PIN फिर से डालें।',
  'error.signout_unconfirmed':
    'इस फ़ोन पर आप साइन आउट हो गए हैं, लेकिन सर्वर से कनेक्शन नहीं हुआ। आपकी शिफ़्ट अगले साइन-इन तक चालू रहेगी।',
  'error.unknown': 'कुछ गड़बड़ हो गई। फिर से कोशिश करें।',
};

/* global document, localStorage */
// Runs before the first paint, so a chosen theme never starts as the other one. The rest is in
// src/theme/theme.js. It is a file and not inline, so a content security policy can stay strict.
(function () {
  try {
    var theme = localStorage.getItem('visitorpass.theme');
    if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme;
  } catch {
    // No storage: the theme follows the system.
  }
})();

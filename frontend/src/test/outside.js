import { vi } from 'vitest';

/** Watch the console. Returns a function with all that left the page: console, URLs, storage. */
export function watchOutside(api) {
  const methods = ['log', 'info', 'warn', 'error', 'debug'];
  const spies = methods.map((name) => vi.spyOn(console, name).mockImplementation(() => {}));
  return () =>
    [
      ...spies.flatMap((spy) => spy.mock.calls.flat().map(String)),
      ...api.calls.map((call) => call.url),
      JSON.stringify({ ...localStorage, ...sessionStorage }),
      window.location.href,
    ].join('\n');
}

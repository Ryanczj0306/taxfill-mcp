import type { Page } from "@playwright/test";

/** Tab as it reaches every button and link. Safari on a Mac passes over them unless Option is held as well. */
export const tabKey = (browserName: string) => (browserName === "webkit" && process.platform === "darwin" ? "Alt+Tab" : "Tab");

/** How the browsers write down that no server answered: Chromium, and WebKit. */
export const REFUSED = /ERR_CONNECTION_REFUSED|Could not connect to /;

/** A reload cancels what the page had asked for, and WebKit writes an error for it, which Playwright can hand on as an
 *  exception (then with "http: /127"). A request to anywhere else is a problem of its own, below. */
const CANCELLED = /^Fetch API cannot load http:\W*127\.0\.0\.1:\d+\/api\/\S* due to access control checks\.$/;

/** What no test lets pass: a console error, a CSP refusal, an uncaught exception, or a request to anywhere else. */
export function watch(page: Page, isOurs: (url: string) => boolean): string[] {
  const problems: string[] = [];
  const wrote = (text: string) => void (CANCELLED.test(text) || problems.push(text));
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && wrote(m.text()));
  page.on("pageerror", (e) => wrote(String(e)));
  page.on("request", (r) => isOurs(r.url()) || problems.push(`left this origin: ${r.url()}`));
  return problems;
}

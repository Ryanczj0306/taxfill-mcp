import { api, ApiError, type AppInfo, type Settings } from "@/lib/api";

export type Boot =
  | { state: "ready"; app: AppInfo; settings: Settings }
  | { state: "no-session" }
  | { state: "stopped" }
  | { state: "failed"; error: unknown };

const TOKEN = /^#t=(.+)$/;

/** Trade the one-time token in the address for the session (a cookie and a key), then load what every page needs. */
export async function openSession(): Promise<Boot> {
  const token = TOKEN.exec(window.location.hash)?.[1];
  try {
    if (token !== undefined) {
      try {
        await api.session(token);
      } catch (error) {
        // A used token is fine when this tab already holds the session: the next call decides.
        if (!(error instanceof ApiError)) throw error;
      }
      // Unless the address has moved on to a page while this waited.
      if (TOKEN.test(window.location.hash)) window.history.replaceState(null, "", `${window.location.pathname}#/`);
    }
    const [app, settings] = await Promise.all([api.app(), api.settings()]);
    return { state: "ready", app, settings };
  } catch (error) {
    if (!(error instanceof ApiError)) return { state: "stopped" };
    return error.status === 401 ? { state: "no-session" } : { state: "failed", error };
  }
}

/** A launch address pasted into an open tab changes only the fragment, so start again to use it. */
export function reloadOnNewToken(): void {
  window.addEventListener("hashchange", () => {
    if (TOKEN.test(window.location.hash)) window.location.reload();
  });
}

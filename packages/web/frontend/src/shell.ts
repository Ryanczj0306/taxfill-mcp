import { useSyncExternalStore } from "react";

/** What the window of the desktop app and this page tell each other. In a browser none of it happens.
 *
 *  The app sets the variable before the page runs, points `window.print` at an address of its own, and sends the event when a
 *  download is on the disk. The page asks for the file by going to an address that the app catches and never loads: it has no
 *  other way to the computer. */
declare global {
  interface Window {
    __TAXFILL_SHELL__?: unknown;
  }
}
export const inShell = () => Boolean(window.__TAXFILL_SHELL__);

export function showFile() {
  const link = document.createElement("a");
  link.href = "taxfill-shell:show-file";
  document.body.append(link);
  link.click();
  link.remove();
}

/** The name of the last file that arrived in the Downloads folder: it is another one where that name was taken. Empty when it
 *  could not be saved. */
let saved: string | undefined;
const listeners = new Set<() => void>();
const setSaved = (name: string | undefined) => {
  saved = name;
  for (const tell of listeners) tell();
};
export const listenToShell = () =>
  window.addEventListener("taxfill:saved", (event) => {
    const name: unknown = (event as CustomEvent<{ name?: unknown } | null>).detail?.name;
    if (inShell() && typeof name === "string") setSaved(name);
  });
/** A new download begins: what is known is about the one before. */
export const forgetSaved = () => setSaved(undefined);
export const useSaved = () =>
  useSyncExternalStore(
    (tell) => {
      listeners.add(tell);
      return () => void listeners.delete(tell);
    },
    () => saved,
  );

import { useSyncExternalStore, type ComponentProps } from "react";

// Hash routes: a reload never asks the server for a page it does not have, and a return's id never reaches a log.
export type Route =
  | { page: "home" | "returns" | "documents" | "identity" | "calculation" | "history" | "settings" | "missing" }
  | { page: "return"; id: string }
  | { page: "practice"; step: number };

export const PRACTICE_STEPS = 4;
const PLAIN = ["returns", "documents", "identity", "calculation", "history", "settings"] as const;

export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const [first, second] = parts;
  if (first === undefined) return { page: "home" };
  if (first === "practice" && parts.length <= 2) {
    const step = second === undefined ? 1 : Number(second);
    if (Number.isInteger(step) && step >= 1 && step <= PRACTICE_STEPS) return { page: "practice", step };
    return { page: "missing" };
  }
  if (first === "returns" && second !== undefined && parts.length === 2) {
    try {
      return { page: "return", id: decodeURIComponent(second) };
    } catch {
      return { page: "missing" };
    }
  }
  const plain = PLAIN.find((name) => name === first);
  return plain && parts.length === 1 ? { page: plain } : { page: "missing" };
}

export const returnPath = (id: string) => `/returns/${encodeURIComponent(id)}`;

export function navigate(path: string, { replace = false } = {}): void {
  if (replace) window.location.replace(`#${path}`);
  else window.location.hash = path;
}

function subscribe(listener: () => void): () => void {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash);
}

export function Link({ to, ...props }: { to: string } & Omit<ComponentProps<"a">, "href">) {
  return <a href={`#${to}`} {...props} />;
}

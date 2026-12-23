import { useSyncExternalStore, type ComponentProps } from "react";

// Hash routes: a reload never asks the server for a page it does not have, and a return's id never reaches a log.
export type Route =
  | { page: "home" | "returns" | "documents" | "identity" | "calculation" | "history" | "settings" | "missing" }
  | { page: "return"; id: string }
  /** `question` is "taxpayer.visa_periods": the question to go to. */
  | { page: "interview"; id: string; step?: string; question?: string }
  | { page: "papers"; id: string; doc?: string; kind?: string }
  /** The return that was filed: how to enter it, its lines, and what happened afterwards. */
  | { page: "filed"; id: string; part?: "lines" | "history" }
  | { page: "questions"; id: string }
  /** The results; `line` is "f1040.25a", one difference opened. */
  | { page: "checkup"; id: string; line?: string }
  | { page: "amend"; id: string }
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
  if (first === "returns" && second !== undefined) return returnRoute(parts.slice(1)) ?? { page: "missing" };
  const plain = PLAIN.find((name) => name === first);
  return plain && parts.length === 1 ? { page: plain } : { page: "missing" };
}

/** returns/<id>, returns/<id>/identity/<step>/<question>, returns/<id>/documents/<doc>, …/documents/new/<kind>,
 *  …/filed, …/filed/lines, …/filed/history, …/questions, …/checkup, …/checkup/<form>.<line>, …/checkup/amend. */
function returnRoute(parts: string[]): Route | undefined {
  let names: string[];
  try {
    names = parts.map(decodeURIComponent);
  } catch {
    return undefined;
  }
  const [id = "", area, first, second] = names;
  if (area === undefined) return { page: "return", id };
  if (area === "identity" && names.length <= 4) return { page: "interview", id, step: first, question: second };
  if (area === "documents" && first === "new" && names.length <= 4) return { page: "papers", id, doc: "new", kind: second };
  if (area === "documents" && names.length <= 3) return { page: "papers", id, doc: first };
  if (area === "filed" && names.length <= 3 && (first === undefined || first === "lines" || first === "history"))
    return { page: "filed", id, part: first };
  if (area === "questions" && names.length === 2) return { page: "questions", id };
  if (area === "checkup" && first === "amend" && names.length === 3) return { page: "amend", id };
  if (area === "checkup" && names.length <= 3) return { page: "checkup", id, line: first };
  return undefined;
}

const path = (...parts: (string | undefined)[]) =>
  parts.flatMap((part) => (part === undefined ? [] : `/${encodeURIComponent(part)}`)).join("");
export const returnPath = (id: string) => path("returns", id);
export const identityPath = (id: string, step?: string, question?: string) =>
  path("returns", id, "identity", step, question);
export const documentsPath = (id: string, doc?: string, kind?: string) => path("returns", id, "documents", doc, kind);
export const filedPath = (id: string, part?: "lines" | "history") => path("returns", id, "filed", part);
export const questionsPath = (id: string) => path("returns", id, "questions");
/** `line` is "f1040.25a". */
export const checkupPath = (id: string, line?: string) => path("returns", id, "checkup", line);
export const amendPath = (id: string) => path("returns", id, "checkup", "amend");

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

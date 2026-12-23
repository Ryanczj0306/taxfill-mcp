import { useSyncExternalStore, type ComponentProps } from "react";
import type { LineRef } from "@/components/checkup/types";

/** The page that sent the person here for one thing, and that this page leads back to. */
const BACKS = ["questions", "results", "draft"] as const;
export type Back = (typeof BACKS)[number];

// Hash routes: a reload never asks the server for a page it does not have, and a return's id never reaches a log.
export type Route =
  | { page: "home" | "returns" | "documents" | "identity" | "calculation" | "history" | "settings" | "missing" }
  | { page: "return"; id: string }
  /** `question` is "taxpayer.visa_periods": the question to go to. */
  | { page: "interview"; id: string; step?: string; question?: string; back?: Back }
  | { page: "papers"; id: string; doc?: string; kind?: string; back?: Back }
  /** The return that was filed: how to enter it, its lines, and what happened afterwards. `lines`: only these are asked for. */
  | { page: "filed"; id: string; part?: "lines" | "history"; lines?: LineRef[]; back?: Back }
  /** `question` is "taxpayer.treaty_exemption": the question to go to. */
  | { page: "questions"; id: string; question?: string }
  /** The results; `line` is "f1040.25a", one difference opened. */
  | { page: "checkup"; id: string; line?: string }
  | { page: "amend"; id: string }
  | { page: "practice"; step: number };

export const PRACTICE_STEPS = 4;
const PLAIN = ["returns", "documents", "identity", "calculation", "history", "settings"] as const;

export function parseRoute(hash: string): Route {
  // A "?" inside a name is written %3F.
  const [names = "", asked = ""] = hash.replace(/^#\/?/, "").split("?");
  const parts = names.split("/").filter(Boolean);
  const [first, second] = parts;
  if (first === undefined) return { page: "home" };
  if (first === "practice" && parts.length <= 2) {
    const step = second === undefined ? 1 : Number(second);
    if (Number.isInteger(step) && step >= 1 && step <= PRACTICE_STEPS) return { page: "practice", step };
    return { page: "missing" };
  }
  if (first === "returns" && second !== undefined) return returnRoute(parts.slice(1), new URLSearchParams(asked)) ?? { page: "missing" };
  const plain = PLAIN.find((name) => name === first);
  return plain && parts.length === 1 ? { page: plain } : { page: "missing" };
}

/** returns/<id>, returns/<id>/identity/<step>/<question>, returns/<id>/documents/<doc>, …/documents/new/<kind>,
 *  …/filed, …/filed/lines, …/filed/lines?lines=<form>.<line>,<schedule>,…, …/filed/history, …/questions/<question>, …/checkup,
 *  …/checkup/<form>.<line>, …/checkup/amend. Identity, Documents and the filed return take ?back=<page>. */
function returnRoute(parts: string[], asked: URLSearchParams): Route | undefined {
  let names: string[];
  try {
    names = parts.map(decodeURIComponent);
  } catch {
    return undefined;
  }
  const [id = "", area, first, second] = names;
  const back = BACKS.find((name) => name === asked.get("back"));
  if (area === undefined) return { page: "return", id };
  if (area === "identity" && names.length <= 4) return { page: "interview", id, step: first, question: second, back };
  if (area === "documents" && first === "new" && names.length <= 4) return { page: "papers", id, doc: "new", kind: second, back };
  if (area === "documents" && names.length <= 3) return { page: "papers", id, doc: first, back };
  if (area === "filed" && names.length <= 3 && (first === undefined || first === "lines" || first === "history"))
    return { page: "filed", id, part: first, lines: first === "lines" ? linesIn(asked.get("lines")) : undefined, back };
  if (area === "questions" && names.length <= 3) return { page: "questions", id, question: first };
  if (area === "checkup" && first === "amend" && names.length === 3) return { page: "amend", id };
  if (area === "checkup" && names.length <= 3) return { page: "checkup", id, line: first };
  return undefined;
}

/** "f1040.13a,sched_1.3,sched_8812": a form's key has no dot, a line can have several. A form alone is all its lines. */
function linesIn(text: string | null): LineRef[] | undefined {
  const lines = (text ?? "").split(",").flatMap((name) => {
    const [, form, line = ""] = /^([^.]+)(?:\.(.+))?$/.exec(name) ?? [];
    return form ? [{ form, line }] : [];
  });
  return lines.length > 0 ? lines : undefined;
}

const path = (...parts: (string | undefined)[]) =>
  parts.flatMap((part) => (part === undefined ? [] : `/${encodeURIComponent(part)}`)).join("");
export const returnPath = (id: string) => path("returns", id);
export const identityPath = (id: string, step?: string, question?: string) =>
  path("returns", id, "identity", step, question);
export const documentsPath = (id: string, doc?: string, kind?: string) => path("returns", id, "documents", doc, kind);
export const filedPath = (id: string, part?: "lines" | "history") => path("returns", id, "filed", part);
/** The typing page with these lines alone, named and marked. One without a line is the whole schedule. */
export const linesPath = (id: string, lines: LineRef[]) =>
  `${filedPath(id, "lines")}?lines=${encodeURIComponent(lines.map(({ form, line }) => (line ? `${form}.${line}` : form)).join(","))}`;
export const questionsPath = (id: string, question?: string) => path("returns", id, "questions", question);
/** `line` is "f1040.25a". */
export const checkupPath = (id: string, line?: string) => path("returns", id, "checkup", line);
export const amendPath = (id: string) => path("returns", id, "checkup", "amend");
/** The same page, which then leads back to where the person came from. For Identity, Documents and the filed return. */
export const withBack = (to: string, back: Back | undefined) => (back ? `${to}${to.includes("?") ? "&" : "?"}back=${back}` : to);
export const backPath = (id: string, back: Back) => (back === "questions" ? questionsPath(id) : back === "results" ? checkupPath(id) : amendPath(id));

let staying = false;
/** `stay`: a page gives itself another address, and the person stays where they are on it. */
export function navigate(path: string, { replace = false, stay = false } = {}): void {
  staying = stay && window.location.hash !== `#${path}`;
  if (replace) window.location.replace(`#${path}`);
  else window.location.hash = path;
}
/** Whether the last change of address was such a one. Asked once for each. */
export function hasStayed(): boolean {
  const stayed = staying;
  staying = false;
  return stayed;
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

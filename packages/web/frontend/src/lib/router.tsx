import { useSyncExternalStore, type ComponentProps } from "react";
import type { LineRef } from "@/components/checkup/types";
import type { Goal } from "@/lib/forms";

/** The page that sent the person here for one thing, and that this page leads back to. */
const BACKS = ["questions", "results", "draft", "calculation", "forms", "export"] as const;
type BackPage = (typeof BACKS)[number];
/** "forms.amend": the forms and the export of a checkup have two goals, and the way back keeps the one the person was at. */
export type Back = BackPage | `${"forms" | "export"}.${Goal}`;
/** The page behind it, for its name. */
export const backPage = (back: Back) => back.split(".")[0] as BackPage;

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
  | { page: "questions"; id: string; question?: string; back?: Back }
  /** The results; `line` is "f1040.25a", one difference opened. */
  | { page: "checkup"; id: string; line?: string }
  | { page: "amend"; id: string }
  /** The figures of a new return. */
  | { page: "figures"; id: string }
  /** State tax of a new return. */
  | { page: "states"; id: string }
  /** The filled forms; `cell` is "f1040.25a", one cell opened. Without a goal, that of the kind of return. */
  | { page: "forms"; id: string; cell?: string; goal?: Goal }
  /** The paper's own questions; `question` is "taxpayer.digital_assets": the question to go to. */
  | { page: "paper"; id: string; question?: string; goal?: Goal; back?: Back }
  | { page: "export" | "steps"; id: string; goal?: Goal }
  /** The differences of a checkup, for printing. */
  | { page: "report"; id: string }
  | { page: "practice"; step: number };

export const PRACTICE_STEPS = 4;
const GOALS: Goal[] = ["file", "amend", "compare", "estimate"];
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
 *  …/checkup/<form>.<line>, …/checkup/amend, …/calculation, …/state, …/forms/<sheet>.<line>, …/paper/<question>, …/export, …/export/steps,
 *  …/report. Identity, Documents, the filed return, the questions and those of the paper take ?back=<page>, the pages of the
 *  forms ?goal=<goal>. */
function returnRoute(parts: string[], asked: URLSearchParams): Route | undefined {
  let names: string[];
  try {
    names = parts.map(decodeURIComponent);
  } catch {
    return undefined;
  }
  const [id = "", area, first, second] = names;
  const back = [...BACKS, ...GOALS.flatMap((name) => [backTo("forms", name), backTo("export", name)])].find((name) => name === asked.get("back"));
  const goal = GOALS.find((name) => name === asked.get("goal"));
  if (area === undefined) return { page: "return", id };
  if (area === "identity" && names.length <= 4) return { page: "interview", id, step: first, question: second, back };
  if (area === "documents" && first === "new" && names.length <= 4) return { page: "papers", id, doc: "new", kind: second, back };
  if (area === "documents" && names.length <= 3) return { page: "papers", id, doc: first, back };
  if (area === "filed" && names.length <= 3 && (first === undefined || first === "lines" || first === "history"))
    return { page: "filed", id, part: first, lines: first === "lines" ? linesIn(asked.get("lines")) : undefined, back };
  if (area === "questions" && names.length <= 3) return { page: "questions", id, question: first, back };
  if (area === "checkup" && first === "amend" && names.length === 3) return { page: "amend", id };
  if (area === "checkup" && names.length <= 3) return { page: "checkup", id, line: first };
  if (area === "calculation" && names.length === 2) return { page: "figures", id };
  if (area === "state" && names.length === 2) return { page: "states", id };
  if (area === "forms" && names.length <= 3) return { page: "forms", id, cell: first, goal };
  if (area === "paper" && names.length <= 3) return { page: "paper", id, question: first, goal, back };
  if (area === "export" && names.length === 2) return { page: "export", id, goal };
  if (area === "export" && first === "steps" && names.length === 3) return { page: "steps", id, goal };
  if (area === "report" && names.length === 2) return { page: "report", id };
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
const forGoal = (to: string, goal: Goal | undefined) => (goal ? `${to}?goal=${goal}` : to);
export const figuresPath = (id: string) => path("returns", id, "calculation");
export const statesPath = (id: string) => path("returns", id, "state");
/** `cell` is "f1040.25a", or "treaty_wages.text" for a page of our own. */
export const formsPath = (id: string, cell?: string, goal?: Goal) => forGoal(path("returns", id, "forms", cell), goal);
export const paperPath = (id: string, question?: string, goal?: Goal) => forGoal(path("returns", id, "paper", question), goal);
export const exportPath = (id: string, goal?: Goal) => forGoal(path("returns", id, "export"), goal);
export const stepsPath = (id: string, goal?: Goal) => forGoal(path("returns", id, "export", "steps"), goal);
export const reportPath = (id: string) => path("returns", id, "report");
/** The same page, which then leads back to where the person came from. For Identity, Documents, the filed return, the
 *  questions and those of the paper. */
export const withBack = (to: string, back: Back | undefined) => (back ? `${to}${to.includes("?") ? "&" : "?"}back=${back}` : to);
const BACK_TO: Record<BackPage, (id: string) => string> = {
  questions: questionsPath,
  results: checkupPath,
  draft: amendPath,
  calculation: figuresPath,
  forms: (id) => formsPath(id),
  export: (id) => exportPath(id),
};
export const backTo = (page: "forms" | "export", goal: Goal | undefined): Back => (goal ? `${page}.${goal}` : page);
export const backPath = (id: string, back: Back) => forGoal(BACK_TO[backPage(back)](id), back.split(".")[1] as Goal | undefined);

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

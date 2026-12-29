import type { Source } from "@/components/checkup/types";
import { at, request, send, type Outcome } from "@/lib/api";

// The shapes of routes/states.py: docs/dev/WEB_CONTRACT.md, "The returns of the states".
export type StateQuestion = {
  id: string;
  control: "yes_no" | "money" | "choice" | "items";
  options: string[];
  params: Record<string, unknown>;
  value: unknown;
};
export type StateProblem = { code: string; kind: "missing" | "unknown" | "out_of_scope"; params: Record<string, unknown> };
export type StateLine = { line: string; amount: string; source: Source };
export type StateComputed = {
  outcome: Outcome;
  forms: Record<string, StateLine[]>;
  notes: { code: string; params: Record<string, unknown> }[];
};
export type StateResult = { form: string; questions: StateQuestion[]; problems: StateProblem[]; computed: StateComputed | null };
export type StateEntry = { state: string; role: string; must_file: boolean; result: StateResult | null };
export type StatesView = {
  revision: string;
  year: number;
  /** Where the person lived and worked is answered. */
  residence_known: boolean;
  due: { date: string; passed: boolean } | null;
  documents: Record<string, { kind: string; payer: string }>;
  states: StateEntry[];
};

export const statesApi = {
  states: (id: string) => request<StatesView>("GET", `${at(id)}/states`),
  /** `value` null takes the answer away. */
  answer: (id: string, change: { state: string; question: string; value: unknown; revision: string }) =>
    request<StatesView>("PUT", `${at(id)}/state-answers`, change),
  draft: async (id: string, state: string, signal: AbortSignal) =>
    (await send("GET", `${at(id)}/states/${encodeURIComponent(state)}/draft`, undefined, signal)).blob(),
  /** Downloads the state's official blank forms: only after the person agreed. */
  blanks: (state: string, forms: string[], year: number, signal: AbortSignal) =>
    request<void>("POST", "/api/blanks", { state, forms, year }, signal),
};

/** What the official forms are called, in both languages. */
export const STATE_FORM_NAMES: Record<string, string> = {
  form540: "Form 540",
  sched_ca_540: "Schedule CA (540)",
  it201: "Form IT-201",
  f1040: "Form 1040",
};
export const FILE_AT: Record<string, { url: string; site: string }> = {
  CA: { url: "https://www.ftb.ca.gov/file/ways-to-file/online/index.html", site: "ftb.ca.gov" },
  NY: { url: "https://www.tax.ny.gov/pit/efile/", site: "tax.ny.gov" },
};

// The shapes in docs/dev/WEB_CONTRACT.md. The client sends ids and codes only, never a path.
export type ReturnKind = "new" | "checkup" | "amend";
export type Language = "zh" | "en";
export type YearInfo = { year: number; status: "filing" | "planning_only" };
export type AppInfo = { version: string; years: YearInfo[]; workspace: string };
export type ReturnRow = {
  id: string;
  year: number;
  return_id: string;
  kind: ReturnKind;
  /** What is on disk: empty, documents, profile, positions or drafts. */
  stage: string;
  /** How many are typed in. */
  documents: number;
  updated: string | null;
};
export type Settings = { language: Language | null };
export type Citation = { title: string; url: string };
export type FormulaStep = { op: string; line?: string; amount?: string };
export type PracticeLine = {
  line: string;
  key: string;
  as_filed: string;
  recomputed: string;
  difference: string;
  source: {
    kind: "document" | "calculation" | "law";
    document_id?: string | null;
    box?: string | null;
    formula?: FormulaStep[] | null;
    citations?: Citation[] | null;
  };
};
export type Outcome = { kind: "owed" | "refund" | "even"; amount: string };
export type Practice = {
  synthetic: true;
  year: number;
  person: { name: string };
  identity: {
    answers: { id: string; value: string | number }[];
    result: {
      status: string;
      return_form: string;
      definitive: boolean;
      reason_codes: string[];
      citations: Citation[];
    };
  };
  documents: { id: string; type: string; issuer: string; boxes: { box: string; amount: string }[] }[];
  lines: PracticeLine[];
  totals: { federal_only: boolean; as_filed: Outcome; recomputed: Outcome; difference: string };
  findings: { code: string; line: string; document_id?: string | null; box?: string | null }[];
};

/** A code with its parameters: the page has the words. */
export type Note = { code: string; params: Record<string, unknown> };
export type Person = "taxpayer" | "spouse";
export type StepId = "status" | "presence" | "household" | "states" | "documents" | "earlier";
export type Control =
  | "yes_no" | "choice" | "date" | "integer" | "country" | "text"
  | "visa_periods" | "presence" | "state_periods" | "dependents" | "filed_forms";
export type YearCount = {
  days: number | null;
  first_day: string | null;
  source: "trips" | "stated" | "before_entry" | "recorded" | null;
  from_trips: number | null;
  through: string | null;
};
export type Question = {
  id: string;
  person: Person;
  step: StepId;
  control: Control;
  state: "open" | "answered" | "unknown";
  value: unknown;
  needed: boolean;
  options?: string[];
  min?: string | number;
  max?: string | number;
  years?: number[];
  /** Presence: the year after, where a count can settle a choice but is not asked for. */
  optional_years?: number[];
  computed?: Record<string, YearCount>;
  notes?: Note[];
  /** Other words for the same question: `code_w` when an entered W-2 shows code W. */
  variant?: string;
  /** Recorded by another program in a way this page cannot change. */
  fixed?: boolean;
};
export type Conclusion = {
  status: string;
  return_form: string;
  definitive: boolean;
  supported: boolean;
  reason_codes: string[];
  facts: Record<string, unknown>;
  missing: { question: string; person?: Person; year?: number }[];
  citations: Citation[];
  /** For a dual-status year: what of it this engine can prepare. */
  limits: { tax_year: number; within: boolean; outside: string[]; inputs_open: number } | null;
};
export type HouseholdConclusion = Conclusion & { spouse: Conclusion | null };
export type Interview = {
  revision: string;
  year: number;
  steps: { id: StepId; state: "todo" | "started" | "done" }[];
  questions: Question[];
  conclusion: HouseholdConclusion;
  handled_later: string[];
};
export type AnswerChange = {
  question: string;
  person: Person;
  state: "answered" | "unknown" | "clear";
  value?: unknown;
  revision: string;
};

export type Owner = "taxpayer" | "spouse" | "joint";
export type BoxSpec = { key: string; label: string; type: string; required: boolean };
export type DocumentKind = { kind: string; title: string; source_url: string; owners: Owner[]; boxes: BoxSpec[] };
export type BoxValues = Record<string, string | boolean>;
export type DocumentCheck = { code: string; boxes: string[]; params: Record<string, unknown> };
export type TaxDocument = {
  id: string;
  kind: string;
  owner: Owner;
  payer: string;
  boxes: BoxValues;
  revision: string;
  missing: string[];
  checks: DocumentCheck[];
};
export type RequiredDocument = { kind: string; status: string };
export type DocumentList = { documents: TaxDocument[]; required: RequiredDocument[] };
export type DocumentInput = { owner: Owner; payer: string; boxes: BoxValues };

export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
    readonly params: Record<string, unknown> = {},
  ) {
    super(code);
  }
}
/** Nothing answered: the terminal window was closed or the command was stopped. */
export class ServerStoppedError extends Error {}

// The second half of the session: unlike the cookie, a browser never sends it to another port of 127.0.0.1. It is kept
// for this tab only, and in memory in case the browser blocks storage.
const KEY = "taxfill_key";
let sessionKey: string | null = null;
function readKey(): string | null {
  try {
    return window.sessionStorage.getItem(KEY) ?? sessionKey;
  } catch {
    return sessionKey;
  }
}
function saveKey(key: string): void {
  sessionKey = key;
  try {
    window.sessionStorage.setItem(KEY, key);
  } catch {
    // This page works; a reload will ask for a new start.
  }
}

type Lost = "no-session" | "stopped";
let onLost: (why: Lost) => void = () => {};
export function setLostHandler(handler: (why: Lost) => void): void {
  onLost = handler;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const key = readKey();
  if (key !== null) headers["X-TaxFill-Key"] = key;
  if (method !== "GET") headers["X-TaxFill"] = "1";
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    onLost("stopped");
    throw new ServerStoppedError();
  }
  if (response.status === 401 && path !== "/api/session") onLost("no-session");
  if (!response.ok) {
    const error = await response.json().then(
      (data: { error?: { code?: unknown; params?: Record<string, unknown> } }) => data.error,
      () => undefined,
    );
    const code = typeof error?.code === "string" ? error.code : "unknown";
    throw new ApiError(code, response.status, error?.params ?? {});
  }
  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError("unknown", response.status);
  }
}

const at = (id: string) => `/api/returns/${encodeURIComponent(id)}`;

export const api = {
  session: async (token: string) => saveKey((await request<{ key: string }>("POST", "/api/session", { token })).key),
  app: () => request<AppInfo>("GET", "/api/app"),
  returns: () => request<ReturnRow[]>("GET", "/api/returns"),
  createReturn: (year: number, kind: ReturnKind) => request<ReturnRow>("POST", "/api/returns", { year, kind }),
  deleteReturn: (id: string) => request<void>("DELETE", at(id)),
  interview: (id: string) => request<Interview>("GET", `${at(id)}/interview`),
  saveAnswer: (id: string, change: AnswerChange) => request<Interview>("PUT", `${at(id)}/answers`, change),
  documentKinds: () => request<DocumentKind[]>("GET", "/api/document-kinds"),
  documents: (id: string) => request<DocumentList>("GET", `${at(id)}/documents`),
  addDocument: (id: string, kind: string, input: DocumentInput) =>
    request<TaxDocument>("POST", `${at(id)}/documents`, { kind, ...input }),
  saveDocument: (id: string, doc: string, revision: string, input: DocumentInput) =>
    request<TaxDocument>("PUT", `${at(id)}/documents/${encodeURIComponent(doc)}`, { revision, ...input }),
  deleteDocument: (id: string, doc: string) =>
    request<void>("DELETE", `${at(id)}/documents/${encodeURIComponent(doc)}`),
  settings: () => request<Settings>("GET", "/api/settings"),
  saveSettings: (settings: Settings) => request<Settings>("PUT", "/api/settings", settings),
  practice: () => request<Practice>("GET", "/api/practice"),
};

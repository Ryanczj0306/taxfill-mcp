import type { AmendmentView, CheckupView, ComputedReturn, LineRef, Problem } from "@/components/checkup/types";

// The shapes in docs/dev/WEB_CONTRACT.md. The client sends ids and codes only, never a path.
export type ReturnKind = "new" | "checkup" | "amend";
export type Language = "zh" | "en";
/** `checkup`: a return filed for this year can be worked out again and compared. `goal`: what the forms of a new return of
 *  this year are for. Null: its figures are not worked out. */
export type YearInfo = { year: number; status: "filing" | "planning_only"; checkup?: boolean; goal?: "file" | "estimate" | null };
export type AppInfo = { version: string; years: YearInfo[]; workspace: string };
export type ReturnRow = {
  id: string;
  year: number;
  return_id: string;
  kind: ReturnKind;
  /** What is on disk: empty, documents, profile, filed, positions or drafts. */
  stage: string;
  /** When the last file that can be signed was made: no page of it is marked. */
  exported: string | null;
  /** Something it was printed from has changed since, so nobody should mail it. */
  outdated: boolean;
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
  /** Other words for the same question: `couple` where two people can file together. */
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
/** The joint return of a couple who are not both residents all year (section 6013(g) and (h)), and whether they can choose it.
 *  `earlier`: whether a choice of an earlier year still holds is asked first. */
export type JointChoice = {
  state: "open" | "in_force" | "not_open" | "not_settled";
  options: JointOption[];
  reasons: string[];
  earlier: boolean;
  /** They made it with the return that was sent: the statement that both signed went with it. */
  made: boolean;
  /** Whether the joint return that was sent had that statement is not known: it is asked before anything else is said. */
  statement_open: boolean;
  /** The last day for Form 4868. Null once it is over. */
  extend_by: string | null;
  /** Whose days are left out as those of a student's or visitor's family, while the other one was none: that is in doubt. */
  family_alone: Person[];
};
/** `first_year_choices`: who makes that choice first. `met`: the day test of the next year is met; else `day` is the first day it can be. */
export type JointOption = { section: "g" | "h"; first_year_choices: Person[]; names: Person[]; met: boolean; day: string | null };
/** `form_8843`: whose days are left out because of an F, J, M or Q visa, and when and where to an own Form 8843 goes. */
export type HouseholdConclusion = Conclusion & {
  spouse: Conclusion | null;
  joint: JointChoice | null;
  form_8843: { people: Person[]; alone_by: string; address: string | null; form: string; citations: Citation[];
    /** The answers know of no income at all: why there may be no return to send beside this form. */
    no_return?: Citation[] } | null;
};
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
/** `more_boxes`: the paper has boxes with amounts that are not in `boxes`. */
export type DocumentKind = {
  kind: string;
  title: string;
  source_url: string;
  owners: Owner[];
  /** False: TaxFill keeps one, and works out no return with it. */
  covered: boolean;
  more_boxes: boolean;
  /** Of an entry about a bank abroad: the currencies there is a rate for. */
  currencies?: string[];
  /** By year and currency, units for one dollar: for the income of the year, and for balances. */
  rates?: Record<string, Record<string, [string, string]>>;
  boxes: BoxSpec[];
};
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
/** `replaced`: the pay stubs that no longer count, because the Form W-2 of that employer is there. `not_covered`: the
 *  papers that TaxFill works out no return with. */
export type DocumentList = { documents: TaxDocument[]; required: RequiredDocument[]; replaced: string[]; not_covered: string[] };
export type DocumentInput = { owner: Owner; payer: string; boxes: BoxValues };

// ── a checkup: the return that was filed ───────────────────────────────────
export type MainForm = "1040" | "1040-NR";
export type KeyLine = LineRef & { label: string; first: boolean };
export type ReadHow = "typed" | "field" | "position";
export type FiledLine = {
  state: "amount" | "blank" | "unread";
  amount: string | null;
  how: ReadHow;
  page: number | null;
  /** Does not count before it is confirmed. */
  confirm: boolean;
};
export type FiledBox = { checked: boolean | null; how: ReadHow; page: number | null; confirm: boolean };
/** A line that is in no form of `lines` was not looked at, which is neither blank nor zero. */
export type Filed = {
  form: MainForm | null;
  filing_status: string | null;
  lines: Record<string, Record<string, FiledLine>>;
  boxes: Record<string, Record<string, FiledBox>>;
  copies: string[];
  confirmed: Record<string, string[]>;
  to_confirm: LineRef[];
};
export type FiledInput = Omit<Filed, "to_confirm">;
export type Preview = Filed & { year: number; notices: Note[] };
/** `interest`: of the amount, interest and penalties; null while it is not answered. */
export type Payment = { kind: "with_return" | "after_filing"; amount: string; paid_on: string; interest: string | null };
export type Adjusted = {
  total_tax: string | null;
  total_payments: string | null;
  overpaid: string | null;
  owed: string | null;
  columns: Record<string, string> | null;
};
/** null is "not answered"; no payments at all is an empty list. */
export type FilingHistory = {
  filed_on: string | null;
  extended: boolean | null;
  /** Lived and worked outside the United States on the due date: two more months for a citizen or tax resident. */
  abroad: boolean | null;
  /** The IRS gave the place more time because of a disaster, and the day it gave. */
  disaster: boolean | null;
  disaster_until: string | null;
  payments: Payment[] | null;
  refund_received: string | null;
  refund_difference: "treasury_offset" | "not_yet_issued" | null;
  irs_changed: boolean | null;
  irs_adjusted: Adjusted | null;
  amended_before: boolean | null;
  spouse_filed: boolean | null;
  /** The joint return had the signed statement that treats a nonresident spouse as a resident (section 6013). */
  joint_statement: boolean | null;
  /** Accounts abroad in earlier years too, with their interest left out, or a letter of the IRS about them. */
  abroad_before: "no" | "yes" | "not_sure" | null;
  /** The return had the interest of every bank and form that is entered. */
  interest_in_full: boolean | null;
  form_8938_sent: "yes" | "no" | "not_sure" | null;
  fica_parts: Record<string, { social_security: string; medicare: string }>;
  fica_repaid: Record<string, string>;
};
export type FiledRecord = {
  revision: string;
  filed: Filed | null;
  /** The last day to send the return, as far as it is certain for this person: without having asked for more time, for
   *  somebody who lived abroad (null: the two more months are not for this person), and with Form 4868. */
  due: string;
  due_abroad: string | null;
  /** Whether a yes to living abroad settles that day. For a resident by days, or an open residency, it stays only possible. */
  due_abroad_sure: boolean;
  due_extended: string;
  history: FilingHistory;
  /** What to ask for when a return is typed: by main form, and by form key for each schedule. */
  key_lines: Record<string, KeyLine[]>;
  /** The lines of Form 1040-X that `irs_adjusted.columns` needs, all of them. */
  adjusted_lines: string[];
  /** By main form: the statuses it has a box for. */
  filing_statuses: Record<string, string[]>;
  /** Lines that hold a number and no money, by form. */
  count_lines: Record<string, string[]>;
};

// ── a checkup: what the calculator still asks ──────────────────────────────
/** Shares that came on one day. */
export type ShareLot = { day: string; shares: string };
/** Interest credited on one day, in the currency of the account. */
export type InterestCredit = { day: string; amount: string };
export type ReturnQuestion = {
  id: string;
  /** Sent back as it is: a person, `dependent_2`, a document's id, or two ids joined by "+". */
  person: string;
  /** `number`: of shares, or for one share. The value is a decimal string with up to six places. `lots`: `ShareLot[]`.
   *  `credits`: `InterestCredit[]`. */
  control: "yes_no" | "money" | "number" | "lots" | "credits" | "choice" | "items" | "amounts" | "date" | "country";
  options: string[];
  state: "open" | "answered" | "unknown";
  value: unknown;
  needed: boolean;
  /** A choice the law offers; nobody has to make it. */
  optional: boolean;
  documents: string[];
  year?: number;
  treaty?: { country: string; citations: Citation[] };
  problem?: "facts_contradict" | "answer_not_readable";
  /** Why a choice that people look for is not among the options. */
  note?: string;
  /** Another wording of the same question: `prompt.<variant>`. */
  variant?: string;
  /** The amount that the question compares with, or that it asks to look for. */
  amount?: string;
  /** What a deposit pays a year by its entry, as "2.54". */
  percent?: string;
  /** ISO days: the first and the last that a question about the time around a sale is about, or those of a deposit. */
  first?: string;
  last?: string;
  /** Of these days, what the papers show and the calculator counts already. */
  on_papers?: ShareLot[];
  /** Of `same_company`: the name on this sale, then those that begin alike, as printed. */
  companies?: string[];
  /** Of a question about interest day by day: the currency of the account, and what the days have to add up to. */
  currency?: string;
  total?: string;
};
/** The returns with the choice and without it. `amounts` are those of all returns of the way together, null with `problems`. */
export type JointWay = {
  way: "joint_by_choice" | "separate_by_choice" | "without_choice";
  amounts: Record<"income" | "adjusted" | "deductions" | "taxable" | "total_tax" | "payments", string> | null;
  /** Refunds less what is owed: below zero is to pay. */
  back: string | null;
  /** What is left of it after the refund that came for the return that was sent, and what was paid on it. Null: not known, or none was sent. */
  still: string | null;
  returns: { person: Person | "both"; why: "no_income" | null; computed: ComputedReturn | null }[];
  problems: Problem[];
  notes: Note[];
};
export type JointChoiceView = {
  revision: string;
  year: number;
  joint: JointChoice | null;
  answers: Record<Person, "choose" | "do_not_choose" | "unknown" | null>;
  /** Where the couple decides now, as "spouse.joint_choice". */
  question: string | null;
  option: JointOption | null;
  ways: JointWay[];
  /** Form 4868 of a couple who wait for a First-Year Choice, until it is due. */
  extension: { tax: string; paid: string; to_pay: string } | null;
};
export type Elsewhere =
  | { place: "questionnaire"; code: string; step: StepId; question: string; person: Person; year?: number }
  | {
      place: "documents";
      code: string;
      document_id?: string;
      documents?: string[];
      document_kind?: string;
      owner?: string;
      box?: string;
      boxes?: string[];
    };
export type ReturnQuestions = {
  revision: string;
  questions: ReturnQuestion[];
  elsewhere: Elsewhere[];
  problems: Problem[];
};
export type ReturnAnswerChange = Omit<AnswerChange, "person"> & { person: string };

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

/** Whether TaxFill still runs. Any answer will do, a refusal too. */
const answers = (headers: Record<string, string>) =>
  fetch("/api/settings", { method: "GET", headers, credentials: "same-origin" }).then(
    () => true,
    () => false,
  );

/** The answer as it comes, for a picture or a file. Every refusal is an ApiError. */
export async function send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
  const key = readKey();
  const session: Record<string, string> = key === null ? {} : { "X-TaxFill-Key": key };
  const headers = { ...session };
  if (method !== "GET") headers["X-TaxFill"] = "1";
  // The browser itself writes the type of a file upload, with its boundary.
  const upload = body instanceof FormData;
  if (body !== undefined && !upload) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      body: body === undefined ? undefined : upload ? body : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    // A browser that cannot send this one request fails in the same way as one that finds nobody there.
    if (await answers(session)) throw new ApiError("unknown", 0);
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
  return response;
}

export async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await send(method, path, body, signal);
  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError("unknown", response.status);
  }
}

export const at = (id: string) => `/api/returns/${encodeURIComponent(id)}`;

export const api = {
  session: async (token: string) => saveKey((await request<{ key: string }>("POST", "/api/session", { token })).key),
  app: () => request<AppInfo>("GET", "/api/app"),
  returns: () => request<ReturnRow[]>("GET", "/api/returns"),
  createReturn: (year: number, kind: ReturnKind) => request<ReturnRow>("POST", "/api/returns", { year, kind }),
  deleteAll: () => request<void>("DELETE", "/api/data"),
  notices: async () => (await request<{ text: string }>("GET", "/api/notices")).text,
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
  filed: (id: string) => request<FiledRecord>("GET", `${at(id)}/filed`),
  /** Reads a PDF. Nothing is saved, and the file's name is not sent. */
  importFiled: (id: string, file: Blob, signal: AbortSignal) => {
    const body = new FormData();
    body.append("file", file, "return.pdf");
    return request<Preview>("POST", `${at(id)}/filed/import`, body, signal);
  },
  saveFiled: (id: string, revision: string, filed: FiledInput) =>
    request<FiledRecord>("PUT", `${at(id)}/filed`, { ...filed, revision }),
  deleteFiled: (id: string) => request<void>("DELETE", `${at(id)}/filed`),
  saveHistory: (id: string, revision: string, history: FilingHistory) =>
    request<FiledRecord>("PUT", `${at(id)}/filed/history`, { history, revision }),
  /** Downloads official blank forms from irs.gov: only after the person agreed. */
  downloadBlanks: (forms: string[], signal: AbortSignal) => request<void>("POST", "/api/blanks", { forms }, signal),
  returnQuestions: (id: string) => request<ReturnQuestions>("GET", `${at(id)}/return-questions`),
  saveReturnAnswer: (id: string, change: ReturnAnswerChange) =>
    request<ReturnQuestions>("PUT", `${at(id)}/return-answers`, change),
  jointChoice: (id: string) => request<JointChoiceView>("GET", `${at(id)}/joint-choice`),
  checkup: (id: string) => request<CheckupView>("GET", `${at(id)}/checkup`),
  amendment: (id: string) => request<AmendmentView>("POST", `${at(id)}/checkup/amendment`),
  settings: () => request<Settings>("GET", "/api/settings"),
  saveSettings: (settings: Settings) => request<Settings>("PUT", "/api/settings", settings),
  practice: () => request<Practice>("GET", "/api/practice"),
};

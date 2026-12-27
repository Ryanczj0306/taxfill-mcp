import type { Sale } from "@/components/checkup/papers";
import type { Problem, Ref, ReturnTotals, Source } from "@/components/checkup/types";
import { at, request, send, type Citation, type Elsewhere, type HouseholdConclusion, type Note, type Outcome, type Owner, type ReturnRow } from "@/lib/api";

// The routes of the forms in docs/dev/WEB_CONTRACT.md, P4. Money is a decimal string, a country its ISO code. Real answers
// are in tests/forms-routes.fixture.json, every code in tests/forms.fixture.json.

/** What a packet is for. `file` and `estimate`: a new return; `compare` and `amend`: a checkup or an amended return. */
export type Goal = "file" | "amend" | "compare" | "estimate";
/** The paper can be signed. A comparison and an estimate take no personal details, and nothing is written on them by hand. */
export const isFiling = (goal: Goal) => goal === "file" || goal === "amend";
/** Why every page would be stamped. None: it is not. */
export type StampReason = "estimate" | "comparison" | "too_early" | "check_failed" | "not_checked" | "question_open" | "by_hand_open";
export type DocumentName = { id: string; kind: string; payer: string | null; owner: Owner; sale?: Sale };

/** Why there are no figures. `amendment`: what the draft of the amended return still needs, which its own page explains. */
export type FormsProblem = Note & { kind: Problem["kind"] | "amendment"; because?: Because[] };
/** The answer or the document that TaxFill has no rule for. */
export type Because =
  | { place: "questions"; person: string; question: string }
  | { place: "questionnaire"; step: string; person: string; question: string }
  | { place: "documents"; document_id: string };
export type Form8843 = NonNullable<HouseholdConclusion["form_8843"]>;
/** `elsewhere` says where in the questionnaire or the documents each can be settled. A question that is a problem and not in
 *  there is asked on the page of the calculator's questions. */
type Unsettled = { problems: FormsProblem[]; elsewhere: Elsewhere[]; form_8843?: Form8843 | null };

// ── the forms ────────────────────────────────────────────────────────────────
/** Shares of the page, from its left and top edge. */
export type Rect = { left: number; top: number; width: number; height: number };
/** `page` counts from 1. Null, and no rect: the place is not on the paper as a field. */
export type Place = { line: string; page: number | null; rects: Rect[] };
/** `copy` is 2 for a second Form 8949. */
export type Sheet = { key: string; form: string; copy: number; role: "amended_return" | "return" | "statement" | "schedule" | "attachment"; sequence: string | null; pages: number;
  /** The page number printed on each page that goes along: [2] for a further copy that is page 2 alone. */
  numbers: number[];
  /** Who a row is about ("dependent_1"); "" is the whole sheet. */
  people: Record<string, string>;
  /** Words of ours across the top, "_____" for a personal detail. */
  top: (Omit<Place, "line"> & { text: string }) | null;
};

/** `filed`: a line of the return as it was sent. `scope`: true of every return made here, and `code` says what. */
export type CellSource = Omit<Source, "kind"> & { kind: Source["kind"] | "filed" | "scope"; code?: string };
/** Something behind a cell that is another now. `filed`: the line meant is one of the return that was sent. */
export type Change = { ref: Ref & { filed?: true }; how: "value" | "added" | "removed"; before: CellValue | null; now: CellValue | null };
/** open: to be looked at. follows, waits: plain arithmetic after lines that are checked, or are not yet. failed: a check found
 *  that it does not fit, and it cannot be confirmed. */
export type CheckState = "open" | "checked" | "changed" | "follows" | "waits" | "failed";
export type Checked = {
  state: CheckState;
  /** Of `changed`: the value that was confirmed, and why it does not count any more. Null: only that it differs is known. */
  before?: CellValue | null;
  changes?: Change[];
};
/** An amount is a decimal string, a count a number, a box always true, words a string. */
export type CellValue = string | number | true;
export type Cell = Place &
  Checked & {
    kind: "amount" | "count" | "box" | "text";
    value: CellValue;
    source: CellSource;
    /** The page of our own that has what the cell has no room for. */
    statement?: string;
    /** The same line of the return that was sent. No difference: nothing was compared there. */
    filed?: { as_filed: string; difference: string | null };
  };
/** A place that stays empty until the export or for good. `what`: the detail ("taxpayer.tax_id"), the question
 *  ("taxpayer.digital_assets") or the code of the entry for the pen. */
export type Blank = Place & { why: "personal" | "question" | "by_hand"; what: string };

/** What the person writes or adds with the pen. `needed`: a stamp stays until it is acknowledged. `page`: as printed. */
export type ByHand = Note & { needed: boolean; at: { sheet: string; line: string; page: number | null }[]; acknowledged: boolean;
  /** Whose sheets it stands on, where each has its own. */
  people?: string[] };
/** A page of our own, in English as it is printed. It is checked as a whole: `{sheet: code, line: "text"}`. */
export type Statement = Note & Checked & { title: string; text: string[]; signed: boolean; citations: Citation[]; inputs: Ref[];
  /** Whose page it is, and who signs it. */
  people: string[] };
export const STATEMENT_LINE = "text";
export type PaperCheck = { part: string; form: string; lines: string[]; relation?: string; status: "PASS" | "FAIL" | "SKIPPED" };

/** The last file that can be signed. `outdated`: something it was printed from has changed since. */
export type Exported = { at: string; outdated: boolean };

export type FormsView = Unsettled & {
  exported: Exported | null;
  /** Sent back with every change and with the export. */
  revision: string;
  /** What the pictures are of. Confirming an item does not change it. */
  figures: string;
  year: number;
  goal: Goal;
  /** What the forms of this return can be for, the usual one first. */
  goals: Goal[];
  /** What this packet brings or costs. Of an amended return beside what was paid or refunded already. */
  outcome: Outcome | null;
  /** Empty without figures; `problems` says why. */
  sheets: Sheet[];
  cells: Record<string, Cell[]>;
  blanks: Record<string, Blank[]>;
  /** The details to ask for before the export, in the order of the paper: "taxpayer.first", "address.zip", "bank.kind". */
  personal: string[];
  /** Questions of the paper that are open and may not stay so. */
  questions_open: number;
  by_hand: ByHand[];
  /** What was answered, by question ("dependent_1.birth_date"): of every question that something on the paper rests on. */
  answers: Record<string, unknown>;
  statements: Statement[];
  checks: PaperCheck[];
  /** What could not be checked here. */
  not_checked: PaperCheck[];
  progress: { items: number; checked: number; changed: number; failed: number };
  stamp: StampReason[];
  /** Part II of Form 1040-X. `own`: the person's words, else the draft. */
  explanation: { text: string; own: boolean } | null;
  notes: Note[];
  documents: DocumentName[];
  /** As in the questionnaire, by person ("taxpayer", "spouse", "dependent_1"): to suggest, not to print. */
  names: Record<string, string>;
};
/** One thing to look at: a cell, or a page of our own. */
export type Item = { sheet: string; line: string };

/** What has to be looked at on a sheet or a page: those with one of these states. */
export const isItem = ({ state }: Checked) => state !== "follows" && state !== "waits";
export const isLeft = ({ state }: Checked) => state === "open" || state === "changed";

// ── the figures ──────────────────────────────────────────────────────────────
export type CalculationView = Unsettled & {
  revision: string;
  year: number;
  goal: Goal;
  computed: {
    form: string;
    filing_status: string;
    outcome: Outcome;
    forms: Record<string, { line: string; amount: string; source: Source | null }[]>;
    notes: Note[];
  } | null;
  /** When the return and its tax are due. Null without figures. */
  due: { date: string; passed: boolean } | null;
  /** Of an estimate: until when tax for the year can be paid ahead. Null once it is too late, and when little will be owed. */
  pay_ahead: string | null;
  /** A joint return by choice that waits for a First-Year Choice: the first day it can be sent, if that is known. */
  wait: { day: string | null } | null;
  questions_open: number;
  documents: DocumentName[];
  /** Lines that hold a number and no money, by form. */
  count_lines: Record<string, string[]>;
};

// ── the paper's own questions ────────────────────────────────────────────────
type Asked = {
  id: string;
  control: "yes_no" | "text" | "date" | "country" | "choice" | "number" | "rows";
  /** Of `text`: suggestions, in the words of the paper. "none" of `rows`: an empty list is an answer too. */
  options: string[];
  /** The letters that the cell takes, or the rows. */
  most: number | null;
  optional: boolean;
};
export type PaperQuestion = Asked & {
  person: string;
  params: Record<string, unknown>;
  state: "open" | "answered" | "by_hand";
  value: unknown;
  /** Of `rows`: an answer is a list of objects with these. */
  columns: Asked[];
  /** The places that wait for it. */
  at: { sheet: string; line: string }[];
  citations: Citation[];
};
export type PaperQuestions = Unsettled & {
  revision: string;
  year: number;
  goal: Goal;
  questions: PaperQuestion[];
  documents: DocumentName[];
};
export type PaperAnswer = {
  question: string;
  person: string;
  /** by_hand: the person writes it on the paper. clear: as if it had never been answered. */
  state: "answered" | "by_hand" | "clear";
  value?: unknown;
  goal?: Goal;
  revision: string;
};

// ── the file ─────────────────────────────────────────────────────────────────
export type PersonDetails = { first: string; last: string; tax_id: string; occupation: string; ip_pin: string };
/** Everything may be left out: it is written by hand then. For one request, and kept nowhere. */
export type Personal = {
  people?: Record<string, Partial<PersonDetails>>;
  /** Two-letter state, or for an address abroad the ISO code of the country and neither state nor ZIP code. */
  address?: Partial<Record<"street" | "apt" | "city" | "state" | "zip" | "foreign_country" | "foreign_province" | "foreign_postal", string>>;
  home_address?: string;
  /** Only of a husband or wife who lives elsewhere. */
  spouse_address?: string;
  phone?: string;
  email?: string;
  bank?: { routing?: string; account?: string; kind?: "checking" | "savings" | null };
};
const FIELD = "body.personal.";
/** The details that a refusal is about, as `FormsView.personal` names them. Empty: it is about something else. */
export function wrongDetails(code: string, params: Record<string, unknown>): string[] {
  if (code === "does_not_fit" || code === "not_printable") return typeof params.field === "string" ? [params.field] : [];
  const fields = code === "invalid_request" && Array.isArray(params.fields) ? (params.fields as unknown[]) : [];
  return fields.flatMap((name) => (typeof name === "string" && name.startsWith(FIELD) ? [name.slice(FIELD.length)] : []));
}
export type ExportedFile = {
  file: Blob;
  /** The year, the form and the time, no name. */
  name: string;
  /** Why it is stamped. Empty: it is not. */
  stamp: StampReason[];
  /** That of the page from now on: what the person will do by hand has been noted. */
  revision: string;
};

// ── what to do with the paper ────────────────────────────────────────────────
export type Step = Note & { citations: Citation[]; needed: boolean };
/** The return needs a form that TaxFill does not make, so its file alone is not what gets mailed. */
export const lacks8938 = (view: Pick<FormsView, "by_hand">) => view.by_hand.some(({ code, needed }) => needed && code === "form_8938");
export const STEP_PARTS = ["sign", "assemble", "pay", "mail", "beside", "keep", "dates"] as const;
export type FilingSteps = Record<(typeof STEP_PARTS)[number], Step[]> & {
  year: number;
  goal: Goal;
  stamp: StampReason[];
  exported: Exported | null;
  names: Record<string, string>;
  outcome: Outcome | null;
  form_8843: Form8843 | null;
};
/** `state`: where the person lives now, null abroad or when not said. `deposit`: a refund goes to a bank account. */
export type StepsAsked = { goal: Goal; state: string | null; foreign: boolean; paid_online: boolean; deposit: boolean };

// ── what happened ────────────────────────────────────────────────────────────
/** `at` is a time, or a date alone for what the person said. */
export type HistoryEvent = Note & { at: string };
export type HistoryRow = {
  return: ReturnRow;
  /** The newest first. */
  events: HistoryEvent[];
  /** Null: nothing is worked out for that year, or it cannot be read. */
  amounts: {
    as_filed: ReturnTotals | null;
    irs_adjusted: ReturnTotals | null;
    /** Of a new return the outcome alone. */
    recomputed: (Partial<ReturnTotals> & { outcome: Outcome }) | null;
    paid: string | null;
    interest: string | null;
    refund_received: string | null;
    refund_offset: string | null;
  } | null;
  /** What could not be read: "filed_damaged" … */
  problems: string[];
};

const query = (asked: Record<string, string | number | undefined>) => {
  const said = Object.entries(asked).flatMap(([name, value]) => (value === undefined ? [] : [[name, String(value)]]));
  return said.length > 0 ? `?${new URLSearchParams(said)}` : "";
};

export const formsApi = {
  calculation: (id: string) => request<CalculationView>("GET", `${at(id)}/calculation`),
  /** Without a goal, that of the kind of return. The first time it takes a second or two: the sheets are filled. */
  forms: (id: string, goal?: Goal, signal?: AbortSignal) => request<FormsView>("GET", `${at(id)}/forms${query({ goal })}`, undefined, signal),
  /** One page as it will be printed, without personal details. 600 to 2400 dots wide. For a canvas or an object URL, which
   *  the page gives back when it is done with it. */
  picture: async (id: string, view: Pick<FormsView, "goal" | "figures">, sheet: string, page: number, width: number, signal?: AbortSignal) =>
    (
      await send(
        "GET",
        `${at(id)}/forms/${encodeURIComponent(sheet)}/${page}${query({ goal: view.goal, figures: view.figures, width })}`,
        undefined,
        signal,
      )
    ).blob(),
  /** All of them or none. */
  check: (id: string, view: Pick<FormsView, "goal" | "revision">, items: Item[], checked = true) =>
    request<FormsView>("PUT", `${at(id)}/forms/checked`, { goal: view.goal, items, checked, revision: view.revision }),
  /** Forgets everything that was checked, a file that cannot be read too. */
  forgetChecked: (id: string) => request<void>("DELETE", `${at(id)}/forms/checked`),
  /** Null brings the draft back. */
  saveExplanation: (id: string, revision: string, text: string | null) =>
    request<FormsView>("PUT", `${at(id)}/forms/explanation`, { text, revision }),
  paperQuestions: (id: string, goal?: Goal) => request<PaperQuestions>("GET", `${at(id)}/paper-questions${query({ goal })}`),
  savePaperAnswer: (id: string, change: PaperAnswer) => request<PaperQuestions>("PUT", `${at(id)}/paper-answers`, change),
  /** The one request that carries personal details. `acknowledged`: what of `by_hand` the person will do. */
  exportFile: async (
    id: string,
    view: Pick<FormsView, "goal" | "revision">,
    personal: Personal,
    acknowledged: Pick<ByHand, "code" | "params">[],
    signal?: AbortSignal,
  ): Promise<ExportedFile> => {
    const body = { goal: view.goal, personal, acknowledged: acknowledged.map(({ code, params }) => ({ code, params })), revision: view.revision };
    const response = await send("POST", `${at(id)}/export`, body, signal);
    const stamp = response.headers.get("X-TaxFill-Stamp") ?? "none";
    return {
      file: await response.blob(),
      name: /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? "TaxFill.pdf",
      stamp: stamp === "none" ? [] : (stamp.split(",") as StampReason[]),
      revision: response.headers.get("X-TaxFill-Revision") ?? view.revision,
    };
  },
  steps: (id: string, asked: StepsAsked) => request<FilingSteps>("POST", `${at(id)}/filing-steps`, asked),
  history: () => request<HistoryRow[]>("GET", "/api/history"),
};

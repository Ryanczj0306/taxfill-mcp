// CheckupView and AmendmentView in docs/dev/WEB_CONTRACT.md. Money is a decimal string.
import type { Citation, Note, Outcome, Person } from "@/lib/api";
import type { Paper } from "./papers";

/** One input of a line: a line of a form, a box of a document, or an answer ("taxpayer.birth_date"). */
export type Ref = { form?: string; line?: string; document_id?: string; box?: string; question?: string };
export type LineRef = { form: string; line: string };
export type Problem = Note & { kind: "missing" | "unknown" | "out_of_scope" };
export type Source = {
  kind: "document" | "calculation" | "law" | "answer";
  op: string;
  inputs: Ref[];
  citations: Citation[];
};
export type Reason = Note & { caused_by: Ref[] };
export type LineDiff = LineRef & {
  as_filed: string;
  recomputed: string;
  difference: string;
  /** Where a difference starts. The others only follow. */
  root: boolean;
  reasons: Reason[];
  /** Null: the line stays blank by the new figures. */
  source: Source | null;
  confirm: boolean;
};
export type DocumentCheckView = Note & {
  check: string;
  lines: Ref[];
  boxes: Ref[];
  not_entered: Ref[];
  as_filed: string | null;
  documents: string | null;
  difference: string | null;
  hints: Note[];
  confirm: boolean;
  citations: Citation[];
};
export type ReturnTotals = {
  total_tax: string | null;
  total_payments: string | null;
  overpaid: string;
  applied: string;
  owed: string;
  penalty: string;
  outcome: Outcome;
};
export type Totals = {
  federal_only: boolean;
  as_filed: ReturnTotals | null;
  assumed_blank: string[];
  irs_adjusted: ReturnTotals | null;
  recomputed: ReturnTotals | null;
  /** Tax alone; `interest` was paid beside it. */
  paid: string | null;
  interest: string | null;
  refund_received: string | null;
  refund_offset: string | null;
  /** Positive: in the person's favour. */
  difference: string | null;
  code: string | null;
  /** Positive: money for the person. Negative: tax still to pay. Null: not known, which is not zero. */
  still_open: string | null;
  direction: Direction;
  /** What went back and forth, then what the new figures make of it: a sentence each. */
  connection: Note[];
  notes: Note[];
  citations: Citation[];
};
export type FicaFinding = Note & {
  document_id: string;
  exempt: { start: string; end: string | null; status: string }[];
  /** The days these taxes were due; `status` is why. */
  due: { start: string; end: string | null; status: string }[];
  social_security: string | null;
  medicare: string | null;
  additional_medicare: string | null;
  withheld: string | null;
  repaid: string;
  /** What is still open of it. */
  amount: string | null;
  at_most: string | null;
  conditions: string[];
};
export type Deadline = Note & {
  /** The earliest that what is known allows: the day to act by. */
  date: string;
  /** Over, whatever the open points turn out to be. */
  passed: boolean;
  /** Over by the day shown, and not if one of `later` is true. */
  unsure: boolean;
  /** What would make it a later day. Without `until` a paper of the IRS names it. */
  later: { why: string; until: string | null }[];
  amount_limit: string | null;
  citations: Citation[];
};
/** Since when interest runs on what is unpaid. */
export type Interest = Pick<Deadline, "date" | "passed" | "unsure"> | null;
export type CheckedPart = { code: string; checks?: string[]; count?: number };
/** The figures of one return, form by form. */
export type ComputedReturn = {
  form: string;
  filing_status: string;
  outcome: Outcome;
  forms: Record<string, { line: string; amount: string; source: Source | null }[]>;
  notes: Note[];
};
export type CheckupView = {
  year: number;
  summary: {
    /** already_changed: the return as first sent differs, and its totals after a later change do not.
     *  balance_unpaid: nothing is left to change, and tax is still to be paid. */
    income_tax: "differences_found" | "already_changed" | "balance_unpaid" | "none_found" | "not_finished";
    fica: "found" | "possible" | "none_found" | "not_checked";
  };
  /** What the person can do now, in this order. */
  next: Note[];
  checked: CheckedPart[];
  filed: { form: string | null; filing_status: string | null } | null;
  to_confirm: LineRef[];
  unread: LineRef[];
  residency: { status: string; starting_date: string | null; first_year_choice: string | null } | null;
  documents: Paper[];
  form_check: {
    code: string;
    filed: string | null;
    expected: string | null;
    residency: string | null;
    conditions: string[];
    filed_status: string | null;
    expected_status: string | null;
    /** The answers that keep out the filing status on the return: "dependent_1.lived_with_you". */
    status_answers: string[];
    /** The return that was sent needed the signed statement of section 6013. */
    statement: boolean;
    /** The day the next year's day test was met, beside `first_year_choice_too_early`. */
    test_met_on: string | null;
    /** Which test of the First-Year Choice the days fail, beside a Form 1040 that a nonresident sent. */
    choice_closed: Note | null;
    /** Until when a couple can still choose to be taxed as residents, beside `joint_return_without_statement`. */
    joint_choice_until: string | null;
    /** Why no such choice is open, beside a joint return that takes one. */
    joint_reasons: string[];
    /** The new figures treat both as residents all year: section 6013(g) or (h). */
    by_choice: "g" | "h" | null;
    education_credit: string | null;
    problems: Problem[];
    citations: Citation[];
  };
  document_checks: DocumentCheckView[];
  totals: Totals;
  /** The amounts with a treaty claim that nobody has decided on, where it would change them. */
  with_treaty: { questions: string[]; recomputed: ReturnTotals; difference: string | null; code: string | null; still_open: string | null } | null;
  line_diffs: LineDiff[];
  /** The return that was sent may lack interest of a bank abroad: then the history asks about earlier years. */
  interest_abroad_in_doubt: boolean;
  /** Line 2b fits another published exchange rate. "asked": interest that is missing would explain it too, and the history asks. */
  other_rate: "used" | "asked" | null;
  /** Lines nobody can work out here, taken over from the filed return. */
  not_compared: (LineRef & { code: string })[];
  arithmetic: (LineRef & { as_filed: string; expected: string; relation: string; confirm: boolean })[];
  fica: {
    /** Why there was nothing to look at. */
    code: string | null;
    params: Note["params"];
    findings: FicaFinding[];
    withheld: string | null;
    repaid: string | null;
    amount: string | null;
    route: string[];
    citations: Citation[];
  };
  deadlines: Deadline[];
  unable: Note[];
  problems: Problem[];
  computed: ComputedReturn | null;
  /** Lines that hold a number and no money, by form. */
  count_lines: Record<string, string[]>;
};

type Bottom = { bottom_line: string; explanation: string[]; citations: Citation[] };
export type Draft1040X = Bottom & {
  columns: { line: string; label: string; original: string | null; net_change: string | null; correct: string | null }[];
  lines: { line: string; amount: string }[];
};
export type Draft1040NR = Bottom & {
  corrected: { form: string; lines: { line: string; amount: string }[] };
  comparison: { role: string; original: string | null; corrected: string | null; change: string | null }[];
  settlement: Record<string, string | null>;
};
/** What a difference leaves to do: pay tax that interest runs on, claim money back in time, or neither. */
export type Direction = "pay" | "claim" | null;
export type AmendmentView = {
  op: "form_1040x" | "amend_1040nr" | null;
  /** The main form of the new figures. */
  form: "1040" | "1040-NR" | null;
  /** Another main form was filed. */
  switch: boolean;
  filed_status: string | null;
  /** Whose signatures it takes. A spouse who died signs no more. */
  signers: Person[];
  expected_status: string | null;
  /** A refund was paid or is on its way, so another one is a further one. */
  further: boolean;
  /** TaxFill writes the reason for Part II of Form 1040-X itself, and asks for none. */
  explained: boolean;
  missing: Note[];
  /** The lines the draft waits for. */
  open_lines: (LineRef & { state: "not_given" | "unread" | "to_confirm" })[];
  /** The return still adds up if all those nobody looked at are blank. */
  blank_fits: boolean;
  totals: Totals;
  /** While tax is unpaid. */
  interest_from: Interest;
  direction: Direction;
  /** What the figures of the draft do not know: the time limit, and a refund that has not come. */
  notes: Note[];
  /** Answers that are still missing and could make this draft void. */
  open: Note[];
  /** The schedules and forms that go with it, with their amounts, and the kinds of documents. */
  attach: { form: string; lines: { line: string; amount: string }[] }[];
  papers: string[];
  /** The states with an income tax where the person lived or worked. Null: not known. */
  states: string[] | null;
  count_lines: Record<string, string[]>;
  result: Draft1040X | Draft1040NR | null;
};

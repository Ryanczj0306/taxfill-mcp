// CheckupView and AmendmentView in docs/dev/WEB_CONTRACT.md. Money is a decimal string.
import type { Citation, Note, Outcome, Owner } from "@/lib/api";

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
export type FicaFinding = Note & {
  document_id: string;
  exempt: { start: string; end: string | null; status: string }[];
  social_security: string | null;
  medicare: string | null;
  additional_medicare: string | null;
  repaid: string;
  amount: string | null;
  at_most: string | null;
  conditions: string[];
};
export type Deadline = Note & { date: string; passed: boolean; amount_limit: string | null; citations: Citation[] };
export type CheckedPart = { code: string; checks?: string[]; count?: number };
export type CheckupView = {
  year: number;
  summary: {
    /** already_changed: the return as first sent differs, and its totals after a later change do not. */
    income_tax: "differences_found" | "already_changed" | "none_found" | "not_finished";
    fica: "found" | "possible" | "none_found" | "not_checked";
  };
  checked: CheckedPart[];
  filed: { form: string | null; filing_status: string | null } | null;
  to_confirm: LineRef[];
  unread: LineRef[];
  residency: { status: string; starting_date: string | null; first_year_choice: string | null } | null;
  documents: { id: string; kind: string; payer: string; owner: Owner }[];
  form_check: {
    code: string;
    filed: string | null;
    expected: string | null;
    residency: string | null;
    conditions: string[];
    filed_status: string | null;
    expected_status: string | null;
    /** The return that was sent needed the signed statement of section 6013. */
    statement: boolean;
    /** The day the next year's day test was met, beside `first_year_choice_too_early`. */
    test_met_on: string | null;
    problems: Problem[];
    citations: Citation[];
  };
  document_checks: DocumentCheckView[];
  totals: {
    federal_only: boolean;
    as_filed: ReturnTotals | null;
    assumed_blank: string[];
    irs_adjusted: ReturnTotals | null;
    recomputed: ReturnTotals | null;
    paid: string | null;
    refund_received: string | null;
    /** Positive: in the person's favour. */
    difference: string | null;
    code: string | null;
    /** Positive: a further refund. Negative: tax still to pay. */
    still_open: string | null;
    direction: Direction;
    notes: Note[];
    citations: Citation[];
  };
  line_diffs: LineDiff[];
  arithmetic: (LineRef & { as_filed: string; expected: string; relation: string; confirm: boolean })[];
  fica: { findings: FicaFinding[]; amount: string | null; route: string[]; citations: Citation[] };
  deadlines: Deadline[];
  unable: Note[];
  problems: Problem[];
  computed: {
    form: string;
    filing_status: string;
    outcome: Outcome;
    forms: Record<string, { line: string; amount: string; source: Source | null }[]>;
    notes: Note[];
  } | null;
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
  missing: Note[];
  direction: Direction;
  /** What the figures of the draft do not know: the time limit, and a refund that has not come. */
  notes: Note[];
  result: Draft1040X | Draft1040NR | null;
};

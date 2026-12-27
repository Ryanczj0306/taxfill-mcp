import { keyOr, type MessageKey, type Params } from "@/i18n";
import type { Note } from "@/lib/api";
import { isZero, subtract } from "@/lib/format";
import type { CheckupView, Interest, LineDiff, Problem, Reason, Totals } from "./types";
import { problemList, unableList, type Words } from "./words";

/** The return as it was sent stands only if one of these is settled: then no amount makes the page say that all is well. */
const PENDING = ["joint_return_without_statement", "first_year_choice_not_recorded", "first_year_choice_day_unknown"] as const;
export const pending = (view: CheckupView) => PENDING.find((code) => view.form_check.conditions.includes(code));
export const differing = (view: CheckupView) => view.document_checks.filter((c) => c.code === "return_lower" || c.code === "return_higher");

// Reasons whose sentence has another name, or needs more than its params.
const SAME: Record<string, MessageKey> = {
  child_credit_lower: "head.child_credit_differs",
  child_credit_higher: "head.child_credit_differs",
  line_left_out: "head.left_out",
  schedule_not_on_return: "head.left_out",
};
/** The reason that says most: a paper before the bare difference, a named cause before the schedule it stands on. */
const LATER = ["documents_differ", "schedule_not_on_return", "arithmetic", "amount_differs"];
const mainReason = (diff: LineDiff): Reason | undefined => {
  const own = diff.reasons.filter((r) => r.code !== "follows");
  return own.find((r) => !LATER.includes(r.code)) ?? own[0];
};
const text = (value: unknown) => (typeof value === "string" ? value : undefined);

/** The question about a treaty claim that the person has not decided on, where the claim would change something. */
export const claimQuestion = (view: CheckupView): string | undefined => {
  if (!view.next.some(({ code }) => code === "settle_treaty")) return undefined;
  const asked = view.with_treaty?.questions ?? view.computed?.notes.find(({ code }) => code === "treaty_not_claimed")?.params.questions;
  return Array.isArray(asked) ? text(asked[0]) : undefined;
};
/** The return makes such a claim, and nothing else differs: until the answer is there, no new amount means anything. */
export const claimWaits = ({ summary, line_diffs }: CheckupView) =>
  summary.income_tax === "not_finished" && line_diffs.some(({ reasons }) => reasons.some(({ params }) => params.answered === false));

/** An amount that no paper has and that goes by no name of its own: the question it comes from says what it is. */
const fromAnswer = (reason: Reason | undefined) =>
  reason !== undefined && SAME[reason.code] === "head.left_out" && !reason.params.about && !(reason.params.documents as unknown[] | undefined)?.length &&
  Array.isArray(reason.params.questions) && reason.params.questions.length === 1;

/** The lines that the totals of the two Schedules A are made of, by what they are for. */
const ITEMIZED: Record<string, Record<string, MessageKey>> = {
  sched_a: {
    4: "head.deduction.medical", 7: "head.deduction.taxes", 10: "head.deduction.interest", 14: "head.deduction.gifts",
    15: "head.deduction.disaster", 16: "head.deduction.other",
  },
  sched_a_nr: { "1b": "head.deduction.state_tax", 5: "head.deduction.gifts", 6: "head.deduction.disaster", 7: "head.deduction.other" },
};

/** Where a difference starts, as one sentence with its amounts and names. */
export function cause(words: Words, diff: LineDiff, computed?: CheckupView["computed"]): string {
  const reason = mainReason(diff);
  const params = reason?.params ?? {};
  const usual = reason && (SAME[reason.code] ?? keyOr(`head.${reason.code}`, "head.amounts"));
  // A claim on the return that the answers do not make: they say no, or nothing yet.
  const key =
    usual && params.answered ? keyOr(`${usual}_answered`, usual)
    : usual === "head.share_cost_as_printed" && !isZero(text(params.added) ?? "0") ? "head.share_cost_as_printed_added"
    : usual === "head.treaty_rate_not_claimed" && (params.percent == null || params.kind == null) ? "head.treaty_rate_not_claimed_some"
    : usual;
  const ready: Params = { was: words.amount(diff, diff.as_filed), now: words.amount(diff, diff.recomputed) };
  if (key !== "head.belongs_on_form") ready.line = words.short(diff);
  const [abroad, us] = ["foreign_interest_left_out", "other_interest_left_out"].map((code) => text(diff.reasons.find((r) => r.code === code)?.params.amount));
  // Beside them a row can differ for a reason of its own, so the difference of the line is not their sum.
  if (abroad && us) return words.t("head.interest_left_out", { amount: words.money(subtract(abroad, `-${us}`) ?? diff.difference), abroad: words.money(abroad), us: words.money(us) });
  if (reason && key === "head.left_out") {
    const about = text(params.about);
    ready.what = about ? words.t(keyOr(`about.${about}`, "form.other")) : words.short({ form: text(params.form), line: text(params.line) });
    ready.amount = words.size(text(params.amount) ?? diff.difference);
  }
  if (reason?.code.startsWith("child_credit_") && params.used != null) return words.fill("head.child_credit_used", params, { ...ready, year: words.year });
  if (key === "head.left_out" && isZero(diff.as_filed)) {
    // "A deduction of $3,400" tells nobody what it is for.
    const schedule = text(params.form) ?? "";
    const what = (computed?.forms[schedule] ?? []).flatMap(({ line, amount }) => {
      const kind = ITEMIZED[schedule]?.[line];
      return kind && !isZero(amount) ? [words.t("head.not_deducted.item", { what: words.t(kind), amount: words.money(amount) })] : [];
    });
    if (what.length > 0) return words.t("head.not_deducted", { what: words.join(what) });
  }
  if (fromAnswer(reason)) return words.fill("head.left_out_answer", params, { ...ready, line: words.short(diff) });
  return words.fill(key ?? "head.amounts", params, ready);
}

/** Dollars of tax on some lines, dollars of income on others, and children on a few: what a difference can come to, to say
 *  the weightiest first. */
const TAX_LINE = /^(f1040(nr)?\.(1[6-9]|2[0-9]|3[0-3])|sched_(2|3|8812)\.|sched_nec\.1[45]|f(2441|8863|8959|8960)\.)/;
/** The tax on a line can also move because the income does. Only what starts here counts. */
const own = ({ as_filed, difference, reasons }: LineDiff) => {
  const { expected, amount } = reasons.find((r) => ["tax_from_rate_schedule", "tax_lookup_differs", "arithmetic", "line_left_out"].includes(r.code))?.params ?? {};
  return Math.abs(Number(text(amount) ?? (text(expected) === undefined ? difference : Number(expected) - Number(as_filed))));
};
const weight = (view: CheckupView, diff: LineDiff) => {
  const { form, line } = diff;
  return own(diff) * (view.count_lines[form]?.includes(line) ? 2000 : TAX_LINE.test(`${form}.${line}`) ? 1 : 0.2);
};

/** Line 2b, where another exchange rate would explain it as well as a mistake: until the person has said which, that is all to say. */
const interestOpen = (words: Words, view: CheckupView): string | undefined => {
  const line = view.other_rate === "asked" ? view.line_diffs.find((d) => d.form === "f1040" && d.line === "2b") : undefined;
  return line && words.t("head.interest_open", { was: words.money(line.as_filed), now: words.money(line.recomputed) });
};
const isInterest = ({ form, line }: LineDiff) => (form === "f1040" && line === "2b") || (form === "sched_b" && /^(interest_|[24]$)/.test(line));

const once = (all: string[]) => [...new Set(all)];

/** Every place where something differs, in words, the weightiest first. */
function causes(words: Words, view: CheckupView): string[] {
  const { form_check: check } = view;
  const { conditions, filed_status, expected_status } = check;
  const has = (code: string) => conditions.includes(code);
  const other = check.code === "other_form";
  const status = has("other_filing_status");
  const waits = interestOpen(words, view);
  const roots = view.line_diffs
    .filter((d) => d.root && !(status && mainReason(d)?.code === "filing_status_differs"))
    .sort((a, b) => weight(view, b) - weight(view, a))
    // One answer can miss on two forms with the same amount. That is one cause.
    .filter((d, i, all) => {
      const from = ({ difference, reasons }: LineDiff) => {
        const reason = reasons.find((r) => fromAnswer(r));
        return reason && `${Math.abs(Number(text(reason.params.amount) ?? difference))} ${String(reason.params.questions)}`;
      };
      return from(d) === undefined || all.findIndex((other) => from(other) === from(d)) === i;
    });
  return once([
    ...(has("joint_return_of_two_nonresidents") ? [words.t("head.joint_return_of_two_nonresidents")] : []),
    ...(has("joint_return_without_statement") ? [words.t("head.joint_return_without_statement")] : []),
    ...(["joint_choice_closed", "joint_choice_not_settled"] as const).filter(has).map((code) => words.t(`head.${code}`)),
    ...(other ? [words.fill("head.other_form", { filed: check.filed, expected: check.expected })] : []),
    ...(has("married_filed_single") ? [words.t("head.married_filed_single")] : []),
    ...(status && !has("married_filed_single") && !has("joint_return_of_two_nonresidents")
      ? [words.fill("head.filing_status_differs", { filed: filed_status, expected: expected_status })]
      : []),
    ...roots.map((d) => (waits && isInterest(d) ? waits : cause(words, d, view.computed))),
    ...(roots.length > 0
      ? []
      : [
          ...differing(view).map((c) =>
            words.t("head.check", { check: words.checkName(c.check), was: words.money(c.as_filed), now: words.money(c.documents) }),
          ),
          ...view.arithmetic.map((a) =>
            words.t("head.arithmetic", { line: words.short(a), was: words.amount(a, a.as_filed), expected: words.amount(a, a.expected) }),
          ),
        ]),
  ]);
}

/** How many open questions come with their reason on the first card. All of them stand further down. */
const REASONS = 3;
export type Headline = { first: string; more: string[];
  /** The questions that are open, each with what it decides. */
  open?: string[] };
/** Without new figures: what is missing, by name, and what hangs on it. */
function missing(words: Words, view: CheckupView): Headline {
  const only = (first: string): Headline => ({ first, more: [] });
  const { t } = words;
  const { form_check: check } = view;
  const problems = view.problems.length > 0 ? view.problems : check.problems;
  const has = (code: string) => check.code === code || problems.some((p) => p.code === code);
  const day = problems.find((p) => p.code === "left_before_year_end")?.params.last_day;
  if (day !== undefined) return only(words.fill("head.left", { last_day: day }));
  if (has("joint_statement_unknown")) return only(t("head.joint_statement_unknown"));
  if (has("joint_choice_not_covered") || has("section_6013_election_not_covered")) return only(t("head.joint_choice_not_covered"));
  const outside = problems.filter((p) => p.kind === "out_of_scope");
  if (outside.length > 0) return only(words.sentences([t("head.outside"), ...problemList(words, outside).slice(0, 1).map((p) => p.text)]));
  if (problems.length > 0 && problems.every((p: Problem) => text(p.params.question) !== undefined)) {
    const asked = new Map(problems.map(({ params }) => [words.question(params.question, text(params.person)), words.why(params.question, text(params.person))]));
    const said = t("head.questions", { questions: words.some([...asked.keys()]) });
    if (asked.size === 1) return only(words.sentences([said, ...asked.values()]));
    return { ...only(said), open: [...asked].slice(0, REASONS).map(([name, value]) => t("answer.pair", { name, value })) };
  }
  const first = problemList(words, problems)[0] ?? unableList(words, view)[0];
  return only(first ? t("head.missing", { reason: first.text }) : t("head.parts_open"));
}

export const interestOf = (view: CheckupView): Interest => view.deadlines.find((d) => d.code === "interest_from") ?? null;
/** The day until which paying costs no interest, while it is not over. */
export const payBy = (interest: Interest) => (interest && !interest.passed && !interest.unsure ? interest.date : undefined);

/** What came out: one sentence, and the ones after it. */
export function headline(words: Words, view: CheckupView): Headline {
  const { t } = words;
  const { summary, totals } = view;
  const open = pending(view);
  // With no figures yet, nothing has been compared that could agree.
  const condition = open ? [t(open === "first_year_choice_day_unknown" && !view.computed ? "head.first_year_choice_day_needed" : `head.${open}`)] : [];
  switch (summary.income_tax) {
    case "differences_found": {
      // The lines are those of the first return. What was changed since is said before them.
      if (totals.irs_adjusted && totals.code !== "no_difference") return { first: t("head.changed_differs"), more: causes(words, view) };
      const [first, ...more] = [...causes(words, view), ...(view.computed ? [] : [missing(words, view).first])];
      const total = totals.code ? words.say("total", { code: totals.code, params: {} }, { difference: totals.difference }) : t("results.summary.differences_found");
      return { first: first ?? total, more };
    }
    case "balance_unpaid": {
      const interest = interestOf(view);
      // What the IRS sent by mistake is no tax, and all of it is that where no interest runs.
      const mistake = interest === null && totals.notes.find(({ code }) => code === "irs_sent_too_much");
      const unpaid = t(interest?.passed ? "head.unpaid" : interest?.unsure ? "head.unpaid_unsure" : "head.unpaid_ahead", { amount: words.size(totals.still_open ?? "0") });
      return { first: eitherWay(words, view) ?? (mistake ? words.say("total.note", mistake) : unpaid), more: condition };
    }
    case "already_changed": {
      const note = totals.notes.find((n) => n.code.startsWith("already_"));
      const first = note ? words.say("total.note", note) : t("results.summary.already_changed");
      return open ? { first: condition[0]!, more: [first] } : { first, more: [] };
    }
    case "none_found":
      return open ? { first: condition[0]!, more: [] } : { first: t("results.summary.none_found"), more: [] };
    case "not_finished":
      if (view.filed === null) return { first: t("head.no_return"), more: [] };
      if (!view.computed) return open ? { first: condition[0]!, more: [missing(words, view).first] } : missing(words, view);
      if (claimWaits(view)) {
        const [first, ...more] = causes(words, view);
        return { first: first!, more };
      }
      if (open) return { first: condition[0]!, more: [] };
      return { first: t(view.to_confirm.length + view.unread.length > 0 ? "head.lines_open" : "head.parts_open"), more: [] };
  }
}

/** The notes that make a difference no more than a comparison: by it nothing is open, to pay or to come back. */
const ASIDE = ["treaty_claim_left_out", "separate_beside_joint", "spouse_return_left_out", "only_a_reading"];
export const asideNotes = ({ notes }: Totals) => notes.filter(({ code }) => ASIDE.includes(code));

/** What is open without a treaty claim that nobody has decided on, and what with it. */
export function eitherWay({ t, size }: Words, { totals, with_treaty: claim }: CheckupView): string | undefined {
  if (!claim || claim.still_open === null || totals.still_open === null) return undefined;
  const part = (open: string) =>
    t(isZero(open) ? "results.now.part.even" : open.startsWith("-") ? "results.now.part.owed" : "results.now.part.back", { amount: size(open) });
  return t("results.now.both", { without: part(totals.still_open), with: part(claim.still_open) });
}

/** A bill that was paid can hold tax and an earlier refund that had to go back. Undefined where the sum does not say so. */
const paidInFull = ({ t, money }: Words, { still_open, connection, notes, paid, recomputed }: Totals): string | undefined => {
  const refund = text(notes.find((n) => n.code === "bill_includes_refund")?.params.refund);
  if (!refund || !paid || recomputed?.outcome.kind !== "owed" || still_open === null || !isZero(still_open) || connection.length > 0) return undefined;
  const tax = recomputed.outcome.amount;
  return subtract(paid, refund) === tax ? t("results.now.paid_in_full", { paid: money(paid), tax: money(tax), refund: money(refund) }) : undefined;
};

/** What is open now, in sentences: what was paid and refunded, what the new figures make of it, and the interest.
 *  Empty where a note says it, or where nothing may be said yet. `asking`: open questions can change the figures. */
export function openNow(words: Words, totals: Totals, interest: Interest, settled?: boolean, asking = false): string[] {
  const { t } = words;
  const { still_open, connection, notes, recomputed } = totals;
  const noted = (code: string) => notes.find((n) => n.code === code);
  if (recomputed === null) return [];
  if (still_open === null)
    return [...ASIDE, "payment_may_hold_interest", "bill_not_explained"].some(noted) ? [] : [t("results.now.unknown")];
  const amount = Number(still_open);
  const awaited = noted("refund_not_arrived")?.params.amount;
  if (amount === 0 && connection.length === 0)
    return settled === undefined ? [] : [paidInFull(words, totals) ?? t(settled ? "results.now.settled" : "results.now.nothing")];
  const moved = connection.some(({ code }) => /^(lowers|raises)_/.test(code));
  const due =
    amount >= 0
      ? []
      : asking
        ? [t("results.now.may_change")]
        : !interest
          ? []
          : interest.passed
            ? [t(moved ? "results.now.interest_unpaid" : "results.now.interest")]
            : [interest.unsure ? t(moved ? "results.now.interest_unpaid_unsure" : "results.now.interest_unsure") : t("results.now.interest_from", { date: words.day(interest.date) })];
  if (noted("claim_time_passed")) return [t("results.now.too_late", { amount: words.size(still_open) })];
  const said = (n: Note) =>
    n.code === "irs_bill_not_owed" && n.params.amount === n.params.bill ? words.fill("results.now.bill_not_owed", n.params) : words.say("total.connection", n);
  if (connection.length > 0) return [...connection.map(said), ...due];
  if (amount < 0) return [t("results.now.owed", { amount: words.size(still_open) }), ...due];
  // The note about the refund that has not come says it all, unless more than that is open.
  const more = subtract(still_open, text(awaited) ?? "0") ?? still_open;
  return Number(more) > 0 ? [t("results.now.back", { amount: words.money(more) }), ...(noted("already_amended") ? [t("results.now.amended")] : [])] : [];
}
/** The notes beside it, without those that a sentence above has said. */
export const notesBeside = (words: Words, totals: Totals) =>
  totals.notes.filter((n) =>
    n.code === "refund_not_arrived" ? !totals.connection.some((c) => c.code === "on_its_way") : !(n.code === "bill_includes_refund" && paidInFull(words, totals)),
  );

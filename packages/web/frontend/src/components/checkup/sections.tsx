import { useState, type ReactNode } from "react";
import { ArrowText, BulletList, Sources } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { keyOr, type MessageKey } from "@/i18n";
import type { Note } from "@/lib/api";
import { formatDate, isZero } from "@/lib/format";
import { amendPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";
import { AllLines, keyOf } from "./difference";
import { asideNotes, claimQuestion, claimWaits, differing, eitherWay, headline, interestOf, notesBeside, openNow, payBy, pending } from "./headline";
import { Amounts, Disclosure, GoLink, LaterDays, Leaves, LINK, SaidList, Section, Steps, Trio } from "./parts";
import type { CheckupView, FicaFinding, ReturnTotals } from "./types";
import { type GoTo, isUnchecked, numbered, openLines, placeOf, unableList, type Words } from "./words";

type Props = { words: Words; view: CheckupView };
export const FICA = "checkup-fica";
const UNABLE = "checkup-unable";
export const LINES = "checkup-lines";
export const DOCUMENTS = "checkup-documents";
/** How many more differences the first card says in a sentence, and conditions about the form. */
const MORE = 2;

const checkNames = (words: Words, checks: string[]) => checks.map(words.checkName).join(words.t("answer.separator"));
/** What the sentences about the form need besides their code. */
const formBeside = ({ form_check: check, problems }: CheckupView) => ({
  filed: check.filed, expected: check.expected, form: check.filed, filed_status: check.filed_status, expected_status: check.expected_status,
  joint_reasons: check.joint_reasons, test_met_on: check.test_met_on, education_credit: check.education_credit,
  last_day: [...problems, ...check.problems].find((p) => p.code === "left_before_year_end")?.params.last_day,
});
/** Which test of the First-Year Choice the days fail: why Form 1040 does not fit after all. */
const choiceClosed = (words: Words, { form_check: { choice_closed: closed } }: CheckupView) => (closed ? [words.say("formcheck.choice_closed", closed)] : []);
/** The one sentence about the form, and what else about the form or the filing status needs a look, in full. */
const formSaid = (words: Words, view: CheckupView) => {
  const { form_check: check } = view;
  const beside = formBeside(view);
  return [
    words.say("formcheck", { code: check.code, params: {} }, beside),
    ...choiceClosed(words, view),
    ...(check.code === "other_form" ? [words.t("results.form.other_rules")] : []),
    ...check.conditions.map((code) => words.say("formcheck.condition", { code, params: {} }, beside)),
    ...(check.conditions.includes("joint_return_without_statement") && check.joint_choice_until
      ? [words.t("results.form.joint_until", { date: words.day(check.joint_choice_until) })]
      : []),
    ...(check.by_choice ? [words.t("results.form.by_choice", { by_choice: check.by_choice })] : []),
  ];
};
/** The page that settles what the form check could not. */
const FORM_PLACE: Record<string, "identity" | "filed" | "history"> = {
  residency_not_settled: "identity",
  filed_form_unknown: "filed",
  joint_statement_unknown: "history",
};
const isAboutBill = ({ code }: Note) => code.startsWith("bill_");

/** What came out: the cause or the outcome in one sentence, the amounts, what is open now. */
export function First({ words, view, reveal }: Props & { reveal: (id: string) => void }) {
  const { t } = words;
  const { summary, totals, form_check: check, fica } = view;
  const { first, more, open = [] } = headline(words, view);
  const unable = unableList(words, view).length;
  // The scholarship can be missing on the return. Nothing is settled then, whatever the amounts say.
  const scholarship = view.unable.filter(({ code }) => code === "scholarship_above_tuition");
  const settled = pending(view) || scholarship.length > 0 ? undefined : ["none_found", "already_changed"].includes(summary.income_tax);
  const claim = claimQuestion(view);
  const waits = claimWaits(view);
  const both = eitherWay(words, view);
  const asking = view.next.some((step) => step.code === "answer_questions") || (claim !== undefined && !view.with_treaty);
  // An unpaid balance is the headline already.
  const now = waits
    ? [t("results.now.waiting")]
    : both
      ? first === both ? [] : [both]
      : summary.income_tax === "balance_unpaid" && totals.connection.length === 0 ? [] : openNow(words, totals, interestOf(view), settled, asking);
  const notes = [...(waits ? [] : notesBeside(words, totals).map((note) => words.say("total.note", note))), ...scholarship.map((note) => words.say("unable", note))]
    .filter((said) => said !== first);
  // The headline has the form itself. What makes it so follows here, in few words.
  const said = [first, ...more];
  const conditions = [
    ...choiceClosed(words, view),
    ...check.conditions
      .filter((code) => !["joint_return_of_two_nonresidents", "married_filed_single", "other_filing_status"].includes(code) && pending(view) !== code)
      .map((code) => words.say("results.form.brief", { code, params: {} }, formBeside(view))),
  ].slice(0, MORE);
  // Both amounts say it better, and so does a headline that asks about the claim.
  const kept = (view.computed?.notes ?? []).filter(
    (n) => n.code === "treaty_not_claimed" && claim && !view.with_treaty && !waits && !totals.notes.some((m) => m.code === "treaty_claim_left_out"),
  );
  const found = summary.fica === "found";
  // Nobody reads that nothing stood out beside a headline that says what did, or before anything was compared.
  const body =
    summary.income_tax !== "not_finished"
      ? t(`results.summary.${summary.income_tax}.body`)
      : pending(view) || waits
        ? undefined
        : found
          ? t("results.first.parts_missing")
          : view.checked.some(({ code }) => code !== "form") ? t("results.summary.not_finished.body") : undefined;
  return (
    <section aria-labelledby="checkup-summary" className="rounded-2xl bg-accent-soft p-5 sm:p-8">
      {first !== t(`results.summary.${summary.income_tax}`) && (
        <p className="text-small font-medium text-accent">{t(`results.summary.${summary.income_tax}`)}</p>
      )}
      <h2 id="checkup-summary" className="mt-1 max-w-[42rem] text-heading font-semibold">
        {first}
      </h2>
      {open.length > 0 && (
        <ul className="mt-2 max-w-[42rem] list-disc space-y-1 pl-5">
          {open.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
      <Sides words={words} view={view} />
      {now.length > 0 && (
        <div id="checkup-now" className="mt-4 max-w-[42rem] border-t border-field pt-3">
          <h3 className="text-small font-medium text-muted">{t("results.now.title")}</h3>
          <p className="font-semibold">{words.sentences(now)}</p>
        </div>
      )}
      {claim && (both || waits) && <GoLink go={words.questionLink(claim)} />}
      <div className="mt-3 max-w-[42rem] space-y-2">
        {check.status_answers.length > 0 && <StatusAnswers words={words} keys={check.status_answers} />}
        {check.joint_choice_until && <p>{t("results.form.joint_until", { date: words.day(check.joint_choice_until) })}</p>}
        {notes.map((text) => (
          <p key={text}>{text}</p>
        ))}
        {kept.map((note) => (
          <p key={note.code}>{words.say("note", note)}</p>
        ))}
        {conditions.filter((text) => !said.includes(text)).map((text) => (
          <p key={text}>{text}</p>
        ))}
        {more.length > 0 && (
          <div>
            <p>{t(totals.irs_adjusted ? "results.first.also_first" : "results.first.also")}</p>
            <ul className="list-disc space-y-1 pl-5">
              {more.slice(0, MORE).map((text) => (
                <li key={text}>{text}</li>
              ))}
            </ul>
            {more.length > MORE && (
              <button type="button" className={LINK} onClick={() => reveal(view.line_diffs.length > 0 ? LINES : DOCUMENTS)}>
                {more.length === MORE + 1 ? t("results.first.more_one") : t("results.first.more", { count: more.length - MORE })}
              </button>
            )}
          </div>
        )}
        {found && (
          <button type="button" className={LINK} onClick={() => reveal(FICA)}>
            {fica.amount === null ? t("results.first.fica_open") : t("results.first.fica", { amount: words.money(fica.amount) })}
          </button>
        )}
      </div>
      <div className="mt-4 max-w-[42rem] space-y-1 border-t border-field pt-3 text-small">
        {check.code === "same_form" && check.conditions.length === 0 && <p>{words.say("formcheck", { code: check.code, params: {} }, formBeside(view))}</p>}
        {check.code === "dual_status_statement" && <p>{words.say("formcheck", { code: check.code, params: {} }, formBeside(view))}</p>}
        {unable > 0 && (
          <button type="button" className={LINK} onClick={() => reveal(UNABLE)}>
            {unable === 1 ? t("results.first.unable_one") : t("results.first.unable", { count: unable })}
          </button>
        )}
        {body && <p>{body}</p>}
        <p className="text-muted">{t("checkup.federal_only")}</p>
      </div>
    </section>
  );
}

/** The answers behind another filing status, each with the way to it. */
function StatusAnswers({ words, keys }: { words: Words; keys: string[] }) {
  return (
    <div>
      <p>{words.t(keys.length === 1 ? "results.first.status_answer" : "results.first.status_answers")}</p>
      <ul>
        {keys.map((key) => (
          <li key={key}>
            <GoLink go={words.questionLink(key)} />
          </li>
        ))}
      </ul>
    </div>
  );
}

/** The outcomes side by side, each under its own name. */
function Sides({ words, view }: Props) {
  const { t } = words;
  const { totals, with_treaty: claim } = view;
  const recomputed = totals.recomputed;
  const sides: { label: MessageKey; side: ReturnTotals | null }[] = [
    { label: "results.first.filed", side: totals.as_filed },
    { label: "results.first.changed", side: totals.irs_adjusted },
    // The answer that is open decides whether these mean anything.
    ...(claimWaits(view) ? [] : [{ label: claim ? "results.first.without_treaty" : "results.first.recomputed", side: recomputed } as const]),
    ...(claim && !claimWaits(view) ? [{ label: "results.first.with_treaty", side: claim.recomputed } as const] : []),
  ];
  const shown = sides.filter(({ label, side }) => side !== null || (label === "results.first.recomputed" && totals.as_filed !== null));
  // What had to be paid was paid.
  const settled = totals.still_open !== null && isZero(totals.still_open) && totals.connection.length === 0;
  const outcome = ({ outcome: { kind, amount } }: ReturnTotals): MessageKey =>
    settled && kind === "owed" && recomputed?.outcome.kind === "owed" && amount === recomputed.outcome.amount ? "results.first.paid" : `results.first.${kind}`;
  if (shown.length === 0) return null;
  return (
    <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-3 sm:gap-x-10">
      {shown.map(({ label, side }) => (
        <div key={label}>
          <dt className="text-fine text-muted">{t(label)}</dt>
          <dd>
            {side === null ? (
              t("results.first.none")
            ) : (
              <>
                <span className="block text-lead font-semibold tabular-nums">{words.money(side.outcome.amount)}</span>
                <span className="text-small">{t(outcome(side))}</span>
              </>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Where the taxable part of a scholarship stands on the return of a tax resident. */
const SCHOLARSHIP = { form: "sched_1", line: "8r" };
/** A step in the words of this result, where the plain sentence of its code says less, or nothing for this case. */
const OWN_WORDS: Record<string, (words: Words, view: CheckupView, step: Note) => string | undefined> = {
  answer_irs: (words, _, { params }) => (params.amount === params.bill ? words.fill("results.next.answer_irs", params) : undefined),
  settle_treaty: (words, view) =>
    claimWaits(view) || view.totals.notes.some((n) => n.code === "treaty_claim_left_out") ? words.t("results.next.treaty_used") : undefined,
  /** Which lines, by name: to fill in, to compare, and schedules that may have been part of it. */
  confirm_lines: (words, view) => {
    const { confirm, fill, forms } = openLines(view);
    const status = view.unable.some(({ code }) => code === "filing_status_unknown") ? [{ form: "", line: "filing_status" }] : [];
    const said = [
      ...(fill.length + status.length > 0 ? [words.t("results.next.fill", { lines: words.places([...status, ...fill]) })] : []),
      ...(confirm.length > 0 ? [words.t("results.next.confirm", { lines: words.places(confirm) })] : []),
      ...(forms.length > 0 ? [words.t("results.next.add_forms", { forms: words.places(forms) })] : []),
    ];
    return said.length > 0 ? words.sentences(said) : undefined;
  },
  /** The question about the interest by name, and the rest only where more is open. */
  add_history: (words, view, step) =>
    view.other_rate === "asked"
      ? words.sentences([words.t("results.next.interest"), ...(view.unable.some(({ code }) => placeOf(code) === "history") ? [words.say("next", step)] : [])])
      : undefined,
  check_scholarship: (words, view, { params }) => (view.filed?.form === "1040" ? words.fill("results.next.scholarship_resident", params) : undefined),
  pay_balance: (words, view, { params }) => {
    const { totals, with_treaty: claim } = view;
    const interest = interestOf(view);
    if (claim?.still_open != null)
      return claim.still_open.startsWith("-")
        ? words.fill("results.next.pay_treaty", {}, { without: words.money(String(params.amount)), with: words.size(claim.still_open) })
        : words.fill("results.next.pay_without_treaty", params);
    if (interest === null && totals.notes.some((n) => n.code === "irs_sent_too_much")) return words.fill("results.next.pay_back", params);
    const day = payBy(interest);
    return day ? words.fill("results.next.pay_by", params, { date: words.day(day) }) : interest?.unsure ? words.fill("results.next.pay_soon", params) : undefined;
  },
  wait_for_refund: (words, { totals }, { params }) =>
    totals.notes.some((n) => n.code === "already_amended") ? words.fill("results.next.wait_amended", params) : undefined,
  /** The employer and the amount, while there is one of them. */
  ask_employer: (words, { fica }) => {
    const [found, ...others] = fica.findings.filter((f) => f.code === "nothing_withheld_while_due" || (f.amount !== null && !isZero(f.amount)));
    if (!found || others.length > 0) return undefined;
    const employer = words.payer(found.document_id);
    if (!employer) return undefined;
    return found.amount === null || isZero(found.amount)
      ? words.t("results.next.ask_why", { employer })
      : words.t("results.next.ask_back", { employer, amount: words.money(found.amount) });
  },
};

/** What the person can do now, a verb first, with the way there where the app has a page for it. */
export function Next({ words, view, reveal }: Props & { reveal: (id: string) => void }) {
  const { t } = words;
  // The first thing to do has the filled button.
  type Draw = (primary: boolean) => ReactNode;
  const way = ({ to, text }: GoTo): Draw => (primary) => (
    <Button asChild variant={primary ? "primary" : "outline"}>
      <Link to={to}>
        <ArrowText>{text}</ArrowText>
      </Link>
    </Button>
  );
  const show = (id: string, text: string): Draw => (primary) => (
    <Button variant={primary ? "primary" : "outline"} onClick={() => reveal(id)}>
      {text}
    </Button>
  );
  const open = view.problems.length > 0 ? view.problems : view.form_check.problems;
  const claim = claimQuestion(view);
  const lines = openLines(view);
  const noted = (code: string) => view.totals.notes.some((n) => n.code === code);
  const actions: Record<string, () => Draw | undefined> = {
    enter_return: () => way(words.link("filed")),
    answer_questions: () => way(open.flatMap((p) => words.problemLink(p) ?? [])[0] ?? words.link("questions")),
    settle_treaty: () => claim ? way(words.questionLink(claim)) : undefined,
    check_residency: () => way(words.link("identity")),
    enter_trips: () => way(words.questionLink("presence")),
    confirm_lines: () => way(words.linesLink(numbered([...lines.confirm, ...lines.fill, ...lines.forms]))),
    add_history: () => way(words.link("history")),
    check_scholarship: () => way(isResident ? words.linesLink([SCHOLARSHIP]) : words.link("documents")),
    check_extension_payment: () => way(words.questionLink("extension_paid")),
    check_payments: () => way(words.link("history")),
    check_repayment: () => way(words.link("history")),
    check_entries: () =>
      view.line_diffs.length > 0
        ? show(LINES, t("results.next.compare"))
        : differing(view).length > 0
          ? show(DOCUMENTS, t("results.next.compare"))
          : way(words.link(noted("bill_not_explained") ? "history" : view.fica.findings.some((f) => f.code === "document_box_missing") ? "documents" : "lines")),
    read_draft: () => way({ to: amendPath(words.id), text: t("results.next.draft") }),
    ask_employer: () => show(FICA, t("results.next.fica")),
    fica_claim: () => show(FICA, t("results.next.fica")),
    check_fbar: () => way(words.questionLink("foreign_accounts_over_10000")),
  };
  const isResident = view.filed?.form === "1040";
  const said = (step: Note): string => {
    const own = OWN_WORDS[step.code]?.(words, view, step);
    return own ?? words.say("next", step);
  };
  const steps = view.next.map((step) => ({ key: step.code, text: said(step), draw: actions[step.code]?.() }));
  const first = steps.find(({ draw }) => draw)?.key;
  return (
    <Section id="checkup-next" title={t("results.next.title")}>
      <Steps items={steps.map(({ key, text, draw }) => ({ key, text, action: draw?.(key === first) }))} />
      <p className="max-w-[42rem] text-small text-muted">{t("checkup.draft")}</p>
    </Section>
  );
}

/** What a note says has to go with the return, by the form's key. An account abroad belongs in Part III of Schedule B. */
const GOES_WITH: Record<string, string> = {
  form_8843_goes_with_it: "f8843", schedule_oi_open: "sched_oi", fbar_due: "sched_b", fbar_not_decided: "sched_b", form_8938_not_checked: "sched_b", fbar_not_due: "sched_b", form_8938_due: "sched_b",
  form_8938_under_limits: "sched_b", form_8938_year_end_missing: "sched_b",
  foreign_accounts_not_entered: "sched_b",
};
/** The notes about the new figures, without those that stand under what could not be checked. */
export const notesOf = (view: CheckupView) =>
  (view.computed?.notes ?? []).filter(
    (note) => !isUnchecked(note) && !(/^scholarship_/.test(note.code) && view.unable.some(({ code }) => code === "scholarship_above_tuition")),
  );

/** What each part of the details came to, for the line beside its name. */
export function results(words: Words, view: CheckupView) {
  const { t } = words;
  const { form_check: check, totals, document_checks, line_diffs, arithmetic, deadlines } = view;
  const apart = differing(view).length;
  const same = document_checks.filter((c) => c.code === "matches").length;
  const roots = line_diffs.filter((d) => d.root).length;
  const [day] = deadlines;
  const notes = notesOf(view);
  const belongs = [...new Set(notes.flatMap(({ code }) => GOES_WITH[code] ?? []))];
  const fica = new Set(view.fica.findings.map((f) => f.code));
  return {
    form:
      check.code === "same_form" || check.code === "dual_status_statement"
        ? check.conditions.length > 0 || check.code === "dual_status_statement"
          ? t("results.detail.form_look")
          : words.fill("results.detail.form_same", { filed: check.filed })
        : check.code === "other_form"
          ? words.fill("results.detail.form_other", { filed: check.filed, expected: check.expected })
          : t("results.detail.form_open"),
    documents: apart === 1 ? t("results.detail.apart_one") : apart > 1 ? t("results.detail.apart", { count: apart }) : same > 0 ? t("results.detail.same", { count: same }) : t("results.detail.none"),
    money: asideNotes(totals).length > 0 || claimWaits(view) ? t("results.detail.form_look") : totals.code ? words.say("total", { code: totals.code, params: {} }, { difference: totals.difference }) : t("results.money.no_figure"),
    lines: line_diffs.length === 1 ? t("results.detail.lines_one") : line_diffs.length > 1 ? t("results.detail.lines", { count: line_diffs.length, roots }) : t("results.detail.lines_none"),
    arithmetic: t("results.detail.sums", { count: arithmetic.length }),
    // What had to go with the return stands outside: a closed fold says it too late.
    notes: words.sentences([
      ...(belongs.length > 0 && view.filed ? [t("results.detail.goes_with", { forms: words.join(belongs.map(words.form)) })] : []),
      t("results.detail.notes", { count: new Set(notes.map((n) => words.say("note", n))).size }),
    ]),
    // Nobody whom it does not concern has to open it to read that.
    fica:
      view.fica.code !== null
        ? words.say("fica.not_checked", { code: view.fica.code, params: view.fica.params })
        : view.summary.fica === "none_found" && fica.has("nothing_withheld_while_due")
          ? t("results.detail.fica_due")
          : view.summary.fica === "none_found" && (fica.has("nothing_withheld_student") || fica.has("nothing_withheld_at_school"))
            ? t("results.detail.fica_student")
            : t(`results.fica.${isSettled(view) ? "settled" : view.summary.fica}`),
    checked: view.checked.map(({ code }) => t(keyOr(`results.checked.${code}`, "doccheck.name.other"))).join(t("answer.separator")),
    dates: !day
      ? ""
      : day.code === "filed_on_time"
        ? words.fill("results.detail.on_time", { ...day.params, date: day.date })
        : t("answer.pair", { name: words.say("deadline", day, day.params), value: words.day(day.date) }),
  };
}

export function Checked({ words, view }: Props) {
  const { t } = words;
  const items = view.checked.map(({ code, checks, count }) => {
    const what = t(keyOr(`results.checked.${code}`, "doccheck.name.other"));
    if (checks) return t("answer.pair", { name: what, value: checkNames(words, checks) });
    return count === undefined ? what : t("results.checked.count", { what, count });
  });
  return <BulletList items={items} />;
}

export function FormCheck({ words, view }: Props) {
  const { t } = words;
  const { form_check: check } = view;
  const [form, ...conditions] = formSaid(words, view);
  const place = FORM_PLACE[check.code];
  const sides = check.expected === check.filed ? (["filed"] as const) : (["filed", "expected"] as const);
  const rows = sides.flatMap((side) => (check[side] ? [{ label: t(`results.form.${side}`), value: words.formTitle(check[side]) }] : []));
  return (
    <Card className="space-y-3">
      <p>{form}</p>
      {rows.length > 0 && (
        <dl className="space-y-2 text-small">
          {rows.map(({ label, value }) => (
            <div key={label}>
              <dt className="text-muted">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {conditions.map((text) => (
        <p key={text}>{text}</p>
      ))}
      {place && <GoLink go={words.link(place)} />}
      <Sources citations={check.citations} />
    </Card>
  );
}

export function DocumentChecks({ words, view }: Props) {
  const { t } = words;
  const apart = differing(view);
  const checks = [...apart, ...view.document_checks.filter((c) => !apart.includes(c))];
  return (
    <>
      {checks.length === 0 ? (
        <p className="text-muted">{t("results.documents.none")}</p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
          {checks.map((check) => (
            <li key={check.check} className="space-y-3 p-5 sm:p-6">
              <h3 className="font-semibold">
                {words.checkName(check.check)}
                <span className="block text-fine font-normal text-muted">{words.join(check.lines.map(words.place))}</span>
              </h3>
              <p>{words.say("doccheck", check, { difference: check.difference })}</p>
              {check.as_filed !== null && check.documents !== null && (
                <Trio
                  cells={[
                    { label: t("results.documents.return"), value: words.money(check.as_filed) },
                    { label: t("results.documents.papers"), value: words.money(check.documents) },
                    { label: t("results.lines.difference"), value: words.money(check.difference, { sign: true }) },
                  ]}
                />
              )}
              {check.hints.map((hint) => (
                <p key={hint.code}>{words.say("dochint", hint)}</p>
              ))}
              {check.confirm && <p className="text-small text-muted">{t("results.confirm_first")}</p>}
              {check.boxes.length > 0 &&
                (apart.includes(check) ? (
                  <Leaves words={words} refs={check.boxes} />
                ) : (
                  <p className="text-small text-muted">{words.some(check.boxes.map(words.paperBox))}</p>
                ))}
              {check.not_entered.length > 0 && (
                <p className="text-small text-muted">
                  {t("results.documents.blank", { boxes: words.some(check.not_entered.map(words.paperBox)) })}
                </p>
              )}
              {apart.includes(check) && <Sources citations={check.citations} />}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export function Arithmetic({ words, view }: Props) {
  const { t } = words;
  return (
    <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
      {view.arithmetic.map((a) => (
        <li key={keyOf(a)} className="space-y-1 p-5 sm:p-6">
          <p>
            {t("results.arithmetic.body", {
              line: words.number(a.line, a.form), form: words.form(a.form), filed: words.amount(a, a.as_filed), expected: words.amount(a, a.expected),
            })}
          </p>
          <p className="break-words text-small text-muted">{words.relation(a.relation, a.form)}</p>
        </li>
      ))}
    </ul>
  );
}

/** As filed, as changed, worked out again, and what really moved: never mixed, each under its own name. */
export function Money({ words, view }: Props) {
  const { t } = words;
  const { totals, computed, with_treaty: claim } = view;
  const [all, setAll] = useState(false);
  const { paid, interest, refund_received, refund_offset, difference, code } = totals;
  // Nobody is asked for a refund where tax was due, nor for a payment where a refund was.
  const before = (totals.irs_adjusted ?? totals.as_filed)?.outcome.kind;
  const moved = [
    ...(paid !== null || before !== "refund" ? [{ label: t("results.money.paid"), amount: paid }] : []),
    ...(interest !== null && !isZero(interest) ? [{ label: t("results.money.interest_paid"), amount: interest }] : []),
    ...(refund_received !== null || before !== "owed" ? [{ label: t("results.money.refunded"), amount: refund_received }] : []),
    ...(refund_offset !== null && !isZero(refund_offset) ? [{ label: t("results.money.offset"), amount: refund_offset }] : []),
  ];
  return (
    <>
      <p className="font-medium">{t("checkup.federal_only")}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Column words={words} title={t("results.money.as_filed")} form={view.filed?.form} totals={totals.as_filed} empty={t("results.money.not_known")}>
          {totals.assumed_blank.length > 0 && (
            <p className="mt-2 text-fine text-muted">{t("results.money.assumed_blank", { lines: words.join(totals.assumed_blank) })}</p>
          )}
        </Column>
        {totals.irs_adjusted && (
          <Column words={words} title={t("results.money.irs_adjusted")} totals={totals.irs_adjusted}>
            {totals.notes.filter(isAboutBill).map((note) => (
              <p key={note.code} className="mt-2 text-small text-muted">
                {words.say("total.note", note)}
              </p>
            ))}
          </Column>
        )}
        <Column
          words={words}
          title={t(claimQuestion(view) ? "results.money.without_treaty" : "results.money.recomputed")}
          form={computed?.form}
          totals={totals.recomputed}
          empty={t("results.money.no_figure")}
          accent
        />
        {claim && <Column words={words} title={t("results.money.with_treaty")} form={computed?.form} totals={claim.recomputed} accent />}
        <Card>
          <h3 className="mb-2 font-semibold">{t("results.money.settled")}</h3>
          <Amounts
            rows={moved.map(({ label, amount }) => ({ label, value: amount === null ? t("history.not_answered") : words.money(amount) }))}
          />
          {moved.some(({ amount }) => amount === null) && <GoLink go={words.link("history")} />}
        </Card>
      </div>
      <div className="max-w-[42rem] space-y-1.5">
        {code && !claimWaits(view) && <p className="font-semibold">{words.say("total", { code, params: {} }, { difference })}</p>}
        {code && totals.irs_adjusted && <p>{t("results.money.against_adjusted")}</p>}
        {asideNotes(totals).map((note) => (
          <p key={note.code}>{words.say("total.note", note)}</p>
        ))}
        <p className="text-small text-muted">{t("results.money.no_interest")}</p>
      </div>
      {code && <Sources citations={totals.citations} />}
      {computed && (
        <Disclosure id="all-lines" summary={t("results.money.all_lines")} open={all} onToggle={() => setAll(!all)}>
          <AllLines words={words} view={view} />
        </Disclosure>
      )}
    </>
  );
}

type ColumnProps = {
  words: Words;
  title: string;
  form?: string | null;
  totals: ReturnTotals | null;
  /** What stands there without totals. */
  empty?: string;
  accent?: boolean;
  children?: ReactNode;
};
function Column({ words, title, form, totals, empty, accent, children }: ColumnProps) {
  const { t } = words;
  const row = (label: MessageKey, amount: string) => (isZero(amount) ? [] : [{ label: t(label), value: words.money(amount) }]);
  return (
    <Card className={cn(accent && totals && "border-accent")}>
      <h3 className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3 font-semibold">
        {title}
        {form && <span className="text-fine font-normal text-muted"> {words.form(form)}</span>}
      </h3>
      {totals === null ? (
        <p className="text-muted">{empty}</p>
      ) : (
        <Amounts
          rows={[
            { label: t("results.money.total_tax"), value: words.money(totals.total_tax) },
            { label: t("results.money.total_payments"), value: words.money(totals.total_payments) },
            ...row("results.money.applied", totals.applied),
            { label: t(`results.money.${totals.outcome.kind}`), value: words.money(totals.outcome.amount), strong: true },
          ]}
        />
      )}
      {totals && !isZero(totals.penalty) && (
        <p className="mt-2 text-small text-muted">
          {t(totals.outcome.kind === "owed" ? "results.money.penalty_in_owed" : "results.money.penalty_in_refund", { amount: words.money(totals.penalty) })}
        </p>
      )}
      {children}
    </Card>
  );
}

export function Notes({ words, view }: Props) {
  return <BulletList items={[...new Set(notesOf(view).map((note) => words.say("note", note)))]} />;
}

/** Withheld without need, and all of it given back since. */
const isRepaid = (finding: FicaFinding) => finding.code === "withheld_while_exempt" && !isZero(finding.repaid);
const isSettled = ({ summary, fica }: CheckupView) => summary.fica === "none_found" && fica.findings.some(isRepaid);

/** What was withheld without need. Once some came back: that, and what is still open. */
const ficaRows = ({ t, money }: Words, { withheld, repaid, amount }: Pick<FicaFinding, "withheld" | "amount"> & { repaid: string | null }) =>
  amount === null || withheld === null
    ? []
    : repaid === null || isZero(repaid)
      ? isZero(withheld) ? [] : [{ label: t("results.fica.withheld"), value: money(withheld), strong: true }]
      : [
          { label: t("results.fica.withheld"), value: money(withheld) },
          { label: t("history.fica_repaid"), value: money(repaid) },
          { label: t("results.fica.amount"), value: money(amount), strong: true },
        ];

export function Fica({ words, view }: Props) {
  const { t } = words;
  const { fica, summary } = view;
  const steps = fica.route.map((code) => words.say("fica.route", { code, params: {} }));
  const several = fica.findings.filter((f) => f.amount !== null && f.withheld !== null && !isZero(f.withheld)).length > 1;
  return (
    <Card className="space-y-5">
      <p>{t("results.fica.intro")}</p>
      <p className="font-semibold">{t(isSettled(view) ? "results.fica.settled" : `results.fica.${summary.fica}`)}</p>
      {fica.findings.map((finding) => (
        <Finding key={finding.document_id} words={words} finding={finding} />
      ))}
      {several && fica.amount !== null && (
        <div className="border-t border-field pt-4">
          <h3 className="mb-1.5 font-semibold">{t("results.fica.together")}</h3>
          <Amounts rows={ficaRows(words, fica)} className="max-w-[30rem]" />
        </div>
      )}
      {steps.length > 0 && (
        <div>
          <h3 className="mb-3 font-semibold">{t(fica.route.includes("keep_the_letter") ? "results.fica.route_done" : "results.fica.route")}</h3>
          <Steps items={steps.map((text) => ({ key: text, text }))} />
        </div>
      )}
      <Sources citations={fica.citations} />
    </Card>
  );
}

function Finding({ words, finding }: { words: Words; finding: FicaFinding }) {
  const { t } = words;
  const { at_most, exempt } = finding;
  const row = (label: string, value: string | null) => (value === null || isZero(value) ? [] : [{ label, value: words.money(value) }]);
  const amounts = [
    ...row(t("history.fica_parts.social_security"), finding.social_security),
    ...row(t("history.fica_parts.medicare"), finding.medicare),
    ...row(t("results.fica.additional"), finding.additional_medicare),
    ...ficaRows(words, finding),
  ];
  return (
    <div className="space-y-3 border-t border-line pt-4">
      <h3 className="font-semibold">{words.paper(finding.document_id)}</h3>
      <p>{words.say("fica", finding, { document_id: finding.document_id })}</p>
      {exempt.length > 0 && (
        <p className="text-small">
          {t("answer.pair", {
            name: t("results.fica.exempt"),
            value: exempt.map((p) => t("answer.pair", { name: words.visa(p.status), value: words.span(p) })).join(t("answer.separator")),
          })}
        </p>
      )}
      {amounts.length > 0 && <Amounts rows={amounts} className="max-w-[30rem]" />}
      {at_most !== null && <p className="font-semibold tabular-nums">{t("results.fica.at_most", { amount: words.money(at_most) })}</p>}
      {(finding.code === "split_needed" || finding.code === "split_over_boxes") && <GoLink go={words.link("history")} />}
      {finding.code === "document_box_missing" && <GoLink go={words.link("documents", words.paperPath(finding.document_id))} />}
      {finding.conditions.length > 0 && <BulletList items={finding.conditions.map((code) => words.say("fica.condition", { code, params: {} }))} />}
    </div>
  );
}

export function Dates({ words, view }: Props) {
  const { t, locale } = words;
  return (
    <>
      <p className="text-muted">{t("results.dates.rule")}</p>
      <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {view.deadlines.map((d) => {
          const about = { ...d.params, amount_limit: d.amount_limit };
          const state = d.passed ? "passed" : d.unsure ? "unsure" : "ahead";
          return (
            <li key={d.code + d.date} className="space-y-1.5 p-5 sm:p-6">
              <h3 className="text-small text-muted">{words.say("deadline", d, about)}</h3>
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                <time dateTime={d.date}>{formatDate(d.date, locale)}</time>
                {state !== "ahead" && d.code !== "filed_on_time" && <Badge>{t(`results.dates.${state}`)}</Badge>}
              </p>
              <p>{words.say("deadline", { code: `${d.code}.${state}`, params: about })}</p>
              {d.code === "interest_from" && d.params.disaster === "unknown" && <p>{t("deadline.interest_from.disaster")}</p>}
              <LaterDays words={words} later={d.later} />
              <Sources citations={d.citations} />
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** Always here and never folded: a clean result is only as good as this list is short. */
export function Unable({ words, view }: Props) {
  const { t } = words;
  const items = unableList(words, view);
  return (
    <Section id={UNABLE} title={t("results.unable.title")}>
      <p className="text-muted">{t(items.length > 0 ? "results.unable.intro" : "results.unable.none")}</p>
      <SaidList items={items} />
      {view.not_compared.length > 0 && (
        <p className="text-small text-muted">
          {words.sentences([...new Set(view.not_compared.map(({ code }) => words.say("not_compared", { code, params: {} })))])}
        </p>
      )}
    </Section>
  );
}

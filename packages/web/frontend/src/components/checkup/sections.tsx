import { useState, type ReactNode } from "react";
import { BulletList, Sources } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { keyOr, type MessageKey } from "@/i18n";
import type { Note } from "@/lib/api";
import { formatDate, isZero } from "@/lib/format";
import { cn } from "@/lib/utils";
import { AllLines, keyOf } from "./difference";
import { Amounts, Disclosure, GoLink, goTo, Leaves, LINK, SaidList, Section, Trio } from "./parts";
import type { CheckupView, FicaFinding, ReturnTotals } from "./types";
import { unableList, type Words } from "./words";

type Props = { words: Words; view: CheckupView };
const UNABLE = "checkup-unable";
const FICA = "checkup-fica";
/** How many open points the first screen names. */
const FIRST = 2;

const differing = (view: CheckupView) => view.document_checks.filter((c) => c.code === "return_lower" || c.code === "return_higher");
const checkNames = (words: Words, checks: string[]) => checks.map(words.checkName).join(words.t("answer.separator"));
/** The one sentence about the form, and what else about the form or the filing status needs a look, in full. */
const formSaid = (words: Words, { form_check: check }: CheckupView) => {
  const { filed, expected, filed_status, expected_status, test_met_on } = check;
  return [
    words.say("formcheck", { code: check.code, params: {} }, { filed, expected }),
    ...(check.code === "other_form" ? [words.t("results.form.other_rules")] : []),
    ...check.conditions.map((code) =>
      words.say("formcheck.condition", { code, params: {} }, { filed_status, expected_status, test_met_on }),
    ),
  ];
};
/** The same in few words, for the first screen: the weightiest conditions come first. The section below it has them all. */
const BRIEF = 2;
const formInBrief = (words: Words, { form_check: check }: CheckupView) => {
  const { filed, expected, filed_status, expected_status, test_met_on } = check;
  const brief = (code: string) => words.say("results.form.brief", { code, params: {} }, { form: filed, filed_status, expected_status, test_met_on });
  return {
    form: check.code === "joint_statement_unknown" ? brief(check.code) : words.say("formcheck", { code: check.code, params: {} }, { filed, expected }),
    conditions: check.conditions.slice(0, BRIEF).map(brief),
  };
};
/** The page that settles what the form check could not. */
const FORM_PLACE: Record<string, "identity" | "filed" | "history"> = {
  residency_not_settled: "identity",
  filed_form_unknown: "filed",
  joint_statement_unknown: "history",
};
/** Said beside the difference already on the first card: without them its figure would mislead. The others are with the money. */
const FIRST_NOTES = new Set(["already_changed_by_irs", "already_amended", "refund_not_arrived", "claim_time_passed", "claim_limited"]);
const isAboutBill = ({ code }: Note) => code.startsWith("bill_");

/** The three questions a person comes with, answered before anything else. */
export function Answers({ words, view }: Props) {
  const { t } = words;
  const { summary, totals, form_check } = view;
  const unable = unableList(words, view);
  const apart = differing(view);
  const roots = view.line_diffs.filter((d) => d.root);
  const { form, conditions } = formInBrief(words, view);
  const formPlace = FORM_PLACE[form_check.code];
  return (
    <section aria-labelledby="checkup-summary" className="rounded-2xl bg-accent-soft p-5 sm:p-8">
      <h2 id="checkup-summary" className="text-heading font-semibold">
        {t(`results.summary.${summary.income_tax}`)}
      </h2>
      <dl className="mt-4 space-y-4">
        <Answer title={t("results.answer.form")}>
          <p className="font-semibold">{form}</p>
          {conditions.map((text) => (
            <p key={text}>{text}</p>
          ))}
          {/* The open answers of the residency have a list of their own further down. */}
          {formPlace && formPlace !== "identity" && <GoLink go={words.link(formPlace)} />}
        </Answer>
        <Answer title={t("results.answer.difference")}>
          <p className="font-semibold">
            {totals.code ? words.say("total", { code: totals.code, params: {} }, { difference: totals.difference }) : t("results.answer.open")}
          </p>
          {totals.notes
            .filter((note) => FIRST_NOTES.has(note.code))
            .map((note) => (
              <p key={note.code}>{words.say("total.note", note)}</p>
            ))}
          {summary.income_tax === "already_changed" ? (
            <p>{t("results.answer.first_sent")}</p>
          ) : roots.length > 0 ? (
            <p>
              {t(roots.length === 1 ? "results.answer.start_one" : "results.answer.start", {
                count: roots.length,
                lines: words.places(roots),
              })}
            </p>
          ) : apart.length > 0 ? (
            <p>{t("results.answer.documents", { checks: checkNames(words, apart.map((c) => c.check)) })}</p>
          ) : (
            view.arithmetic.length > 0 && <p>{t("results.answer.arithmetic")}</p>
          )}
          <p className="text-small text-muted">{t("checkup.federal_only")}</p>
        </Answer>
        <Answer title={t("results.answer.unable")}>
          {unable.length === 0 ? (
            <p>{t("results.answer.unable_none")}</p>
          ) : (
            <>
              <p>
                {t(
                  unable.length === 1 ? "results.answer.unable_one" : unable.length > FIRST ? "results.answer.unable_first" : "results.answer.unable_count",
                  { count: unable.length },
                )}
              </p>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {unable.slice(0, FIRST).map(({ text }) => (
                  <li key={text}>{text}</li>
                ))}
              </ul>
              {unable.length > FIRST && (
                <button type="button" className={LINK} onClick={() => goTo(UNABLE)}>
                  {t("results.answer.see_unable")}
                </button>
              )}
            </>
          )}
        </Answer>
        {(summary.fica === "found" || summary.fica === "possible") && (
          <Answer title={t("results.answer.fica")}>
            <p>
              {summary.fica === "possible"
                ? t("results.answer.fica_possible")
                : view.fica.amount === null
                  ? t("results.answer.fica_found_open")
                  : t("results.answer.fica_found", { amount: words.money(view.fica.amount) })}
            </p>
            <button type="button" className={LINK} onClick={() => goTo(FICA)}>
              {t("results.answer.fica_see")}
            </button>
          </Answer>
        )}
      </dl>
      {/* Below the answers, so that on a phone all three stand on the first screen. */}
      <div className="mt-4 space-y-2 border-t border-field pt-3">
        <p className="max-w-[42rem]">{t(`results.summary.${summary.income_tax}.body`)}</p>
        <p className="text-small text-muted">{t("checkup.draft")}</p>
      </div>
    </section>
  );
}

function Answer({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t border-field pt-3">
      <dt className="text-small font-medium text-muted">{title}</dt>
      <dd className="max-w-[42rem]">{children}</dd>
    </div>
  );
}

export function Checked({ words, view }: Props) {
  const { t } = words;
  if (view.checked.length === 0) return null;
  const items = view.checked.map(({ code, checks, count }) => {
    const what = t(keyOr(`results.checked.${code}`, "doccheck.name.other"));
    if (checks) return t("answer.pair", { name: what, value: checkNames(words, checks) });
    return count === undefined ? what : t("results.checked.count", { what, count });
  });
  return (
    <Section id="checkup-checked" title={t("results.checked.title")}>
      <BulletList items={items} />
    </Section>
  );
}

export function FormCheck({ words, view }: Props) {
  const { t } = words;
  const { form_check: check } = view;
  const [form, ...conditions] = formSaid(words, view);
  const place = FORM_PLACE[check.code];
  const sides = check.expected === check.filed ? (["filed"] as const) : (["filed", "expected"] as const);
  const rows = sides.flatMap((side) => (check[side] ? [{ label: t(`results.form.${side}`), value: words.formTitle(check[side]) }] : []));
  return (
    <Section id="checkup-form" title={t("results.form.title")}>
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
    </Section>
  );
}

export function DocumentChecks({ words, view }: Props) {
  const { t } = words;
  const apart = differing(view);
  const checks = [...apart, ...view.document_checks.filter((c) => !apart.includes(c))];
  return (
    <Section id="checkup-documents" title={t("results.documents.title")}>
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
    </Section>
  );
}

export function Arithmetic({ words, view }: Props) {
  const { t } = words;
  if (view.arithmetic.length === 0) return null;
  return (
    <Section id="checkup-arithmetic" title={t("results.arithmetic.title")}>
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
    </Section>
  );
}

/** As filed, as changed, worked out again, and what really moved: never mixed, each under its own name. */
export function Money({ words, view }: Props) {
  const { t } = words;
  const { totals, computed } = view;
  const [all, setAll] = useState(false);
  const { paid, refund_received, still_open, difference, code } = totals;
  // Nobody is asked for a refund where tax was due, nor for a payment where a refund was.
  const before = (totals.irs_adjusted ?? totals.as_filed)?.outcome.kind;
  const moved = [
    ...(paid !== null || before !== "refund" ? [{ label: t("results.money.paid"), amount: paid }] : []),
    ...(refund_received !== null || before !== "owed" ? [{ label: t("results.money.refunded"), amount: refund_received }] : []),
  ];
  return (
    <Section id="checkup-money" title={t("results.money.title")}>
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
        <Column words={words} title={t("results.money.recomputed")} form={computed?.form} totals={totals.recomputed} empty={t("results.money.no_figure")} accent />
        <Card>
          <h3 className="mb-2 font-semibold">{t("results.money.settled")}</h3>
          <Amounts
            rows={moved.map(({ label, amount }) => ({ label, value: amount === null ? t("history.not_answered") : words.money(amount) }))}
          />
          {moved.some(({ amount }) => amount === null) && <GoLink go={words.link("history")} />}
        </Card>
      </div>
      <div className="max-w-[42rem] space-y-1.5">
        {code && <p className="font-semibold">{words.say("total", { code, params: {} }, { difference })}</p>}
        {code && totals.irs_adjusted && <p>{t("results.money.against_adjusted")}</p>}
        {totals.notes
          .filter((note) => !isAboutBill(note))
          .map((note) => (
            <p key={note.code}>{words.say("total.note", note)}</p>
          ))}
        {code && still_open === null && <p>{t("results.money.still_open_unknown")}</p>}
        {still_open !== null && (
          <p>
            {t("answer.pair", {
              name: t("results.money.still_open"),
              value: isZero(still_open)
                ? words.money(still_open)
                : `${t(still_open.startsWith("-") ? "results.money.owed" : "results.money.refund")} ${words.size(still_open)}`,
            })}
          </p>
        )}
        <p className="text-small text-muted">{t("results.money.no_interest")}</p>
      </div>
      {code && <Sources citations={totals.citations} />}
      {computed && (
        <Disclosure id="all-lines" summary={t("results.money.all_lines")} open={all} onToggle={() => setAll(!all)}>
          <AllLines words={words} view={view} />
        </Disclosure>
      )}
    </Section>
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
            ...row("results.money.penalty", totals.penalty),
            { label: t(`results.money.${totals.outcome.kind}`), value: words.money(totals.outcome.amount), strong: true },
          ]}
        />
      )}
      {children}
    </Card>
  );
}

export function Notes({ words, view }: Props) {
  const notes = view.computed?.notes ?? [];
  if (notes.length === 0) return null;
  return (
    <Section id="checkup-notes" title={words.t("results.notes.title")}>
      <BulletList items={[...new Set(notes.map((note) => words.say("note", note)))]} />
    </Section>
  );
}

export function Fica({ words, view }: Props) {
  const { t } = words;
  const { fica, summary } = view;
  const steps = fica.route.map((code) => words.say("fica.route", { code, params: {} }));
  const repaid = fica.route.includes("keep_the_letter");
  return (
    <Section id={FICA} title={t("results.fica.title")}>
      <Card className="space-y-5">
        <p>{t("results.fica.intro")}</p>
        <p className="font-semibold">
          {t(summary.fica === "none_found" && fica.findings.some(isRepaid) ? "results.fica.settled" : `results.fica.${summary.fica}`)}
        </p>
        {fica.findings.map((finding) => (
          <Finding key={finding.document_id} words={words} finding={finding} />
        ))}
        {fica.amount !== null && !isZero(fica.amount) && (
          <p className="flex flex-wrap items-baseline justify-between gap-x-4 border-t border-field pt-4 font-semibold">
            <span>{t("results.fica.total")}</span>
            <span className="text-heading tabular-nums">{words.money(fica.amount)}</span>
          </p>
        )}
        {steps.length > 0 && (
          <div>
            <h3 className="mb-1.5 font-semibold">{t(repaid ? "results.fica.route_done" : "results.fica.route")}</h3>
            {steps.length > 1 ? (
              <ol className="list-decimal space-y-1.5 pl-5">
                {steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            ) : (
              <p>{steps}</p>
            )}
          </div>
        )}
        <Sources citations={fica.citations} />
      </Card>
    </Section>
  );
}

/** Held back without need, and given back since. */
const isRepaid = (finding: FicaFinding) => finding.code === "withheld_while_exempt" && !isZero(finding.repaid);

function Finding({ words, finding }: { words: Words; finding: FicaFinding }) {
  const { t } = words;
  const { amount, at_most, repaid, exempt } = finding;
  const row = (label: string, value: string | null) => (value === null || isZero(value) ? [] : [{ label, value: words.money(value) }]);
  const amounts = [
    ...row(t("history.fica_parts.social_security"), finding.social_security),
    ...row(t("history.fica_parts.medicare"), finding.medicare),
    ...row(t("results.fica.additional"), finding.additional_medicare),
    ...row(t("history.fica_repaid"), repaid),
    ...row(t("results.fica.amount"), amount).map((r) => ({ ...r, strong: true })),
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
  if (view.deadlines.length === 0) return null;
  return (
    <Section id="checkup-dates" title={t("results.dates.title")}>
      <p className="text-muted">{t("results.dates.rule")}</p>
      <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {view.deadlines.map((d) => {
          const about = { ...d.params, amount_limit: d.amount_limit };
          return (
            <li key={d.code + d.date} className="space-y-1.5 p-5 sm:p-6">
              <h3 className="text-small text-muted">{words.say("deadline", d, about)}</h3>
              <p className="flex flex-wrap items-center gap-2 font-semibold">
                <time dateTime={d.date}>{formatDate(d.date, locale)}</time>
                {d.passed && <Badge>{t("results.dates.passed")}</Badge>}
              </p>
              <p>{words.say("deadline", { code: `${d.code}.${d.passed ? "passed" : "ahead"}`, params: about })}</p>
              <Sources citations={d.citations} />
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

/** Always here and never folded: a clean result is only as good as this list is short. */
export function Unable({ words, view }: Props) {
  const { t } = words;
  const items = unableList(words, view);
  return (
    <Section id={UNABLE} title={t("results.unable.title")}>
      <p className="text-muted">{t(items.length > 0 ? "results.unable.intro" : "results.answer.unable_none")}</p>
      <SaidList items={items} />
    </Section>
  );
}

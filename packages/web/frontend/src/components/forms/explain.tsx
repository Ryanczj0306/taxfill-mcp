import { useId, type ReactNode } from "react";
import { Sources } from "@/components/common";
import { Amounts, GoLink, LINK, Trio } from "@/components/checkup/parts";
import type { Ref } from "@/components/checkup/types";
import { Alert } from "@/components/ui/alert";
import { keyOr, type MessageKey } from "@/i18n";
import { STATEMENT_LINE, type Cell, type CellValue, type Change, type Checked } from "@/lib/forms";
import { formatMoney, isZero } from "@/lib/format";
import { checkupPath, Link } from "@/lib/router";
import { cn } from "@/lib/utils";
import type { Fact, Facts } from "./facts";
import { addressOf, leavesOf, PART_II, waitsFor } from "./order";

/** Places named before "and N more". */
const MANY = 6;

export function Part({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={cn("space-y-1.5", className)}>
      <h2 id={id} className="font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** What a place rests on, one to a row with its amount. A name leads to where it can be looked at or corrected. */
function FactList({ facts, total, more }: { facts: Fact[]; total?: { name: string; value: string }; more?: string }) {
  return (
    <dl className="text-small">
      {facts.map(({ key, name, value, to }) => (
        <div key={key} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 border-b border-line last:border-b-0">
          <dt className="min-w-0">
            {to ? (
              <Link to={to} className={cn(LINK, "font-normal")}>
                {name}
              </Link>
            ) : (
              <span className="block py-2.5">{name}</span>
            )}
          </dt>
          <dd className="max-w-[14rem] text-right tabular-nums wrap-anywhere">{value}</dd>
        </div>
      ))}
      {more && (
        <div className="py-2 text-muted">
          <dt>{more}</dt>
        </div>
      )}
      {total && (
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 border-t border-field py-2 font-semibold">
          <dt>{total.name}</dt>
          <dd className="text-right tabular-nums">{total.value}</dd>
        </div>
      )}
    </dl>
  );
}

const STATE_TAX = ["sched_a.5a", "sched_a_nr.1a"];
/** The notes that are about one place, by its number on the forms of 2025 (`Facts.home`). All of them stand on the page of
 *  all forms too. */
const NOTES_AT: Record<string, string[]> = {
  schedule_b_added_with_cents: ["sched_b.2", "f1040.2b", "f1040nr.2b"],
  digital_assets_in_figures: ["f1040.digital_assets.yes", "f1040nr.digital_assets.yes"],
  green_card_without_steps: ["f8843.13.no", "sched_oi.c.no"],
  treaty_residence_differs: ["sched_oi.b"],
  expatriation_rules: ["sched_oi.d1.yes", "sched_oi.d2.yes"],
  itemized_larger_than_standard: ["f1040nr.12"],
  deductions_not_allowed_for_nonresident: ["f1040nr.12", "sched_a_nr.8"],
  state_tax_on_exempt_wages_left_out: ["sched_a_nr.1a"],
  voluntary_plan_not_deducted: STATE_TAX,
  flat_local_tax_not_deducted: STATE_TAX,
  new_york_insurance_not_deducted: STATE_TAX,
  wa_cares_not_deducted: STATE_TAX,
  gifts_without_itemizing: ["f1040.12f"],
  projected_from_paystub: ["f1040.1a", "f1040.25a", "f1040nr.1a", "f1040nr.25a"],
  newer_paystub_exists: ["f1040.1a", "f1040nr.1a"],
  federal_public_benefit_not_paid: ["f1040.32b", "sched_3a.8"],
  underpayment_penalty_not_figured: ["f1040.37", "f1040nr.37"],
  capital_loss_left_for_next_year: ["f1040.7a", "f1040nr.7a", "sched_d.21"],
  share_loss_rests_on_answer: ["f1040.7a", "sched_d.21"],
  share_price_fell_or_split: ["f1040.7a"],
  share_pay_added: ["f1040.8", "f1040nr.8", "sched_1.8k"],
  share_pay_may_be_on_w2: ["f1040.8", "f1040nr.8", "sched_1.8k"],
  share_pay_rests_on_answer: ["f1040.8", "f1040nr.8", "sched_1.8k"],
  wash_sale_keep: ["f1040.7a", "sched_d.21"],
  wash_sales_worked_out: ["f1040.7a", "sched_d.21"],
  bought_loss_without_wash_sale: ["f1040.7a", "sched_d.21"],
  broker_loss_not_in_cost: ["f1040.7a", "sched_d.21"],
  loss_told_not_in_cost: ["f1040.7a", "sched_d.21"],
  broker_loss_taken_out: ["f1040.7a", "sched_d.21"],
  earlier_loss_not_asked: ["f1040.7a", "sched_d.21"],
  loss_under_a_gain: ["f1040.7a", "sched_d.21"],
  adjusted_cost_below_box_1e: ["f1040.7a", "sched_d.21"],
  days_of_an_earlier_year_missing: ["f1040.7a", "sched_d.21"],
  last_year_loss_not_added: ["f1040.7a", "sched_d.21"],
  new_shares_taken_last_year: ["f1040.7a", "sched_d.21"],
  earlier_loss_can_hold_pay: ["f1040.7a", "sched_d.21"],
  earlier_loss_can_hold_this_year: ["f1040.7a", "sched_d.21"],
  term_by_the_days: ["f1040.7a", "sched_d.21"],
  new_shares_in_a_total: ["f1040.7a", "sched_d.21"],
  order_of_sales_can_matter: ["f1040.7a", "sched_d.21"],
  share_paid_is_whole_cost: ["f1040.7a", "sched_d.21"],
  share_pay_over_label: ["f1040.7a", "sched_d.21"],
  capital_loss_limit_while_married: ["f1040.7a", "sched_d.21"],
  itemized_limits_while_married: ["f1040.12e", "sched_a.5e", "sched_a.mortgage_insurance"],
  standard_deduction_while_married: ["f1040.12b", "f1040.12e"],
  age_amount_while_married: ["f1040.12e"],
  spouse_age_as_head_of_household: ["f1040.12e", "f1040.12d.spouse_born_before_jan_2_1961", "f1040.12d.spouse_born_before_jan_2_1962", "f1040.12d.spouse_blind"],
  unmarried_by_law_on_separate_return: ["f1040.12e", "f1040.filing_status.mfs"],
  medicare_tax_limit_while_married: ["f8959.5", "f8959.18"],
  medicare_tax_limit_while_married_same_tax: ["f8959.5"],
  investment_tax_limit_while_married: ["f8960.14", "f8960.17"],
  investment_tax_limit_while_married_same_tax: ["f8960.14"],
  investment_tax_limit_after_living_apart: ["f8960.14", "f8960.17"],
  child_credit_income_too_high: ["f1040.19"],
  foreign_tax_credit_not_claimed: ["f1040.20"],
  foreign_tax_credit_needs_form_1116: ["f1040.20"],
  foreign_bank_tax_not_credited: ["f1040.20", "f1040.2b"],
  foreign_interest_counted: ["f1040.2b", "sched_b.2", "sched_b.4"],
  foreign_interest_in_two_parts: ["f1040.2b", "sched_b.2", "sched_b.4"],
  long_deposit_part: ["f1040.2b", "sched_b.2", "sched_b.4"],
  foreign_rates_provisional: ["f1040.2b"],
  schedules_not_changed: ["f1040x.1"],
  first_year_choice_late: [addressOf("first_year_choice", STATEMENT_LINE)],
};

/** Said beside the row of Schedule B that rests on the same account: they name the rate. */
const OF_THE_ACCOUNT = new Set(["foreign_interest_counted", "foreign_interest_in_two_parts", "long_deposit_part", "deposit_taxed_at_the_end"]);
const COST_OF_SHARES = new Set(["share_cost", "share_cost_adjustment"]);

/** What is to be known about these places, or about a page of our own. */
export function Notes({ f, sheet, lines }: { f: Facts; sheet: string; lines: string[] }) {
  // The cost of shares from an employer is said beside its own row, which rests on the same Form 1099-B.
  const costs = f.view.cells[sheet]?.filter(({ line, source }) => lines.includes(line) && COST_OF_SHARES.has(source.op)) ?? [];
  const behind = (id: unknown) => costs.some(({ source }) => source.inputs.some((ref) => ref.document_id === id || ref.question?.startsWith(`${String(id)}.`)));
  const accounts = f.home(sheet, "").startsWith("sched_b.")
    ? (f.view.cells[sheet] ?? []).filter(({ line }) => lines.includes(line)).flatMap(({ source }) => source.inputs.map((ref) => ref.document_id))
    : [];
  const notes = f.view.notes.filter(({ code, params }) => (code === "share_cost" ? behind(params.document_id) : (OF_THE_ACCOUNT.has(code) && accounts.includes(String(params.document_id))) || lines.some((line) => NOTES_AT[code]?.includes(f.home(sheet, line)))));
  if (notes.length === 0) return null;
  return (
    <Part title={f.t("forms.notes.here")}>
      {notes.map((note) => (
        <p key={JSON.stringify(note)}>{f.packetNote(note)}</p>
      ))}
    </Part>
  );
}

/** What stood there when it was confirmed, and what is another now. */
export function Changed({ f, kind, now, item }: { f: Facts; kind?: Cell["kind"]; now?: CellValue; item: Checked }) {
  const { t } = f;
  if (item.state !== "changed") return null;
  const before = item.before ?? undefined;
  const differs = before !== undefined && now !== undefined && String(before) !== String(now);
  const said = ({ ref, how, before: was, now: is }: Change) => {
    const what = f.fact(ref, { filed: ref.filed }).name;
    const [from, to] = [f.plain(was), f.plain(is)];
    if (how === "added") return t("forms.changed.added", { what });
    if (how === "removed") return t("forms.changed.removed", { what });
    return from && to ? t("forms.changed.value", { what, before: from, now: to }) : t("forms.changed.plain", { what });
  };
  // What the person changed comes first, and the sums that followed from it can be opened.
  const changes = item.changes ?? [];
  const [own, sums] = [changes.filter(({ ref }) => ref.line === undefined), changes.filter(({ ref }) => ref.line !== undefined)];
  const list = (some: Change[]) => <ul>{[...new Set(some.map(said))].map((text) => <li key={text}>{text}</li>)}</ul>;
  return (
    <Alert>
      <h2 className="font-semibold">{t("forms.changed.title")}</h2>
      {differs && kind && now !== undefined ? (
        <Amounts
          className="max-w-[22rem]"
          rows={[
            { label: t("forms.changed.was"), value: f.show(kind, before) },
            { label: t("forms.changed.now"), value: f.show(kind, now) },
          ]}
        />
      ) : (
        <p>{t(before === undefined ? "forms.changed.unknown" : kind === "amount" || kind === "count" ? "forms.changed.only" : "forms.changed.words")}</p>
      )}
      {changes.length > 0 && (
        <>
          <p className="mt-2 font-medium">{t("forms.changed.why")}</p>
          {list(own.length > 0 ? own : sums)}
          {own.length > 0 && sums.length > 0 && (
            <details>
              <summary className="min-h-11 content-center">{t("forms.changed.sums", { count: sums.length })}</summary>
              {list(sums)}
            </details>
          )}
        </>
      )}
    </Alert>
  );
}

/** What does not fit, with the places it is about. */
export function Failed({ f, sheet, cells }: { f: Facts; sheet: string; cells: Cell[] }) {
  const { t } = f;
  const failed = cells.filter(({ state }) => state === "failed");
  if (failed.length === 0) return null;
  const checks = f.view.checks.filter((check) => check.status === "FAIL" && check.form === sheet && check.lines.some((line) => failed.some((cell) => cell.line === line)));
  return (
    <Alert tone="error">
      <h2 className="font-semibold">{t("forms.failed.here")}</h2>
      {[...new Set(checks.map(f.check))].map((text) => (
        <p key={text}>{text}</p>
      ))}
      <p className="mt-2">{t("forms.failed.what")}</p>
      <p className="mt-2">{t("forms.failed.engine")}</p>
    </Alert>
  );
}

const AS_ENTERED = new Set(["", "sum_boxes", "entered", "period_share"]);
/** The question behind the button "Matches", by what the amount rests on. */
export function askAbout({ source }: Cell): MessageKey {
  // Something worked out of a box or an answer, such as pay less the part that a treaty exempts, stands on no paper.
  if (source.op === "count") return "forms.ask.count";
  if (AS_ENTERED.has(source.op) && source.kind === "document") return "forms.ask.document";
  if (AS_ENTERED.has(source.op) && source.kind === "answer") return "forms.ask.answer";
  if (source.kind === "filed") return "forms.ask.filed";
  if (source.kind === "scope") return "forms.ask.law";
  return source.inputs.length > 0 ? "forms.ask.worked" : "forms.ask.law";
}

/** Where one place comes from: boxes and answers with a link to each, or the lines it is worked out from, with their amounts. */
export function Origin({ f, sheet, cell }: { f: Facts; sheet: string; cell: Cell }) {
  const { t } = f;
  const { source, kind, value } = cell;
  if (source.kind === "scope") return <p>{t(keyOr(`scope.${source.code}`, "op.other"), { year: f.year })}</p>;
  const filed = source.kind === "filed";
  const blank = (ref: Ref) => ref.line !== undefined && !filed && !f.view.cells[ref.form ?? ""]?.some(({ line }) => line === ref.line);
  const zero = source.inputs.filter(blank);
  // A line that only copies a blank one still names it.
  const facts = source.inputs.filter((ref) => zero.length === source.inputs.length || !blank(ref)).map((ref) => f.fact(ref, { sheet, filed }));
  const printed = f.view.checks.flatMap(({ relation: said, form, part }) => (said && form === sheet && part === "relations" && said.startsWith(`${cell.line} == `) ? [said] : []));
  // The calculator says "copied" or "added" where the form takes the smaller of several amounts.
  const among = source.inputs.length > 1 ? printed.find((said) => said.includes("min(")) : undefined;
  const step = filed && source.op === "copy" ? "op.as_filed" : among && source.op === "copy" ? "op.smaller_of" : among && source.op === "add" ? "op.calculate" : f.step(source.op);
  // Beside "copied from another line", a sum would be a second answer to the same question. A line is not named in its own limit.
  const relation = among?.replace(`min(${cell.line}, `, "min(") ?? (source.op === "copy" ? undefined : printed[0]);
  const cents = source.kind === "document" && facts.some(({ value: held }) => held && /\.(?!00)\d\d$/.test(held));
  const amount = kind === "amount" || kind === "count";
  return (
    <>
      {/* A single box is not added up. */}
      {source.op && !(source.op === "sum_boxes" && facts.length === 1) && <p>{t(step)}</p>}
      {filed && !source.op && <p>{t("op.as_filed")}</p>}
      {facts.length > 0 && (
        <FactList facts={facts} total={amount && (facts.length > 1 || cents) ? { name: t("forms.how.result"), value: f.show(kind, value) } : undefined} />
      )}
      {amount && zero.length > 0 && facts.length > zero.length - 1 && zero.length < source.inputs.length && <p className="text-small text-muted">{t("forms.how.zero")}</p>}
      {cents && <p className="text-small text-muted">{t("forms.how.whole")}</p>}
      {relation && <p className="text-small text-muted">{t("forms.how.printed", { relation: f.relation(relation, sheet) })}</p>}
    </>
  );
}

/** Where the rest is, when the form has only room for "See attached statement". */
export function OnPage({ f, cell }: { f: Facts; cell: Cell }) {
  if (!cell.statement) return null;
  return (
    <div>
      <p>{f.t("forms.on_page")}</p>
      <GoLink go={{ to: f.path(addressOf(cell.statement, STATEMENT_LINE)), text: f.title(cell.statement) }} />
    </div>
  );
}

/** One amount: what it is, what stands there, where it comes from, and what to do about it. The heading is the page's. */
export function Explain({ f, sheet, cell }: { f: Facts; sheet: string; cell: Cell }) {
  const { t } = f;
  const about = f.about(sheet, cell);
  const waits = cell.state === "waits" ? waitsFor(f.view, cell).map((ref) => f.fact(ref, { sheet })) : [];
  const { filed, source } = cell;
  return (
    <div className="space-y-6">
      <Failed f={f} sheet={sheet} cells={[cell]} />
      <Changed f={f} kind={cell.kind} now={cell.value} item={cell} />
      {about && <p>{about}</p>}
      <OnPage f={f} cell={cell} />
      {waits.length > 0 && (
        <Part title={t("forms.waits.title")}>
          <p>{t("forms.waits.body")}</p>
          <FactList facts={waits.slice(0, MANY)} more={waits.length > MANY ? t("results.lines.more", { count: waits.length - MANY }) : undefined} />
        </Part>
      )}
      {cell.state === "follows" && <p>{t("forms.follows.body")}</p>}
      <Part title={t(source.kind === "calculation" || source.kind === "law" ? "forms.how.title" : cell.kind === "text" ? "forms.from.words" : "forms.from.title")}>
        <Origin f={f} sheet={sheet} cell={cell} />
      </Part>
      <Notes f={f} sheet={sheet} lines={[cell.line]} />
      {filed && (
        <Part title={t("forms.filed.title")}>
          <Trio
            cells={[
              { label: t("forms.filed.was"), value: formatMoney(filed.as_filed) },
              { label: t("forms.filed.now"), value: formatMoney(String(cell.value)) },
              ...(filed.difference === null ? [] : [{ label: t("forms.filed.difference"), value: formatMoney(filed.difference, { sign: true }) }]),
            ]}
          />
          {filed.difference === null ? (
            <p className="text-small text-muted">{t("forms.filed.none")}</p>
          ) : (
            !isZero(filed.difference) && <GoLink go={{ to: checkupPath(f.id, addressOf(sheet, cell.line)), text: t("forms.filed.why") }} />
          )}
        </Part>
      )}
      <Sources citations={source.citations} />
      {source.citations.length === 0 && source.kind === "calculation" && <p className="text-fine text-muted">{t("results.steps.printed")}</p>}
    </div>
  );
}

/** After "Not right": everything that was entered and that this place rests on, however far back. */
export function WhereToCorrect({ f, sheet, cells, onGo }: { f: Facts; sheet: string; cells: Cell[]; onGo: () => void }) {
  const { t } = f;
  const facts = [...new Map(cells.flatMap((cell) => leavesOf(f.view, cell)).map((leaf) => [JSON.stringify(leaf), leaf])).values()];
  const filed = facts.filter((leaf) => leaf.filed).map(({ ref }) => f.fact(ref, { filed: true }));
  const part2 = sheet === PART_II.sheet && cells.some(({ line }) => line === PART_II.line);
  const entered = facts.filter((leaf) => !leaf.filed && leaf.ref.question !== PART_II.line).map(({ ref }) => f.fact(ref));
  return (
    // The person leaves for the page of the fact: this place is remembered for the way back.
    <div onClick={(event) => (event.target as HTMLElement).closest("a") && onGo()} className="space-y-2 rounded-xl border border-accent bg-accent-soft p-4 text-small">
      {part2 && <p>{t("forms.wrong.part2")}</p>}
      {entered.length > 0 && (
        <>
          <p>{t("forms.wrong.body")}</p>
          <FactList facts={entered} />
        </>
      )}
      {filed.length > 0 && (
        <>
          <p>{t("forms.wrong.filed")}</p>
          <FactList facts={filed} />
        </>
      )}
      {entered.length + filed.length === 0 && !part2 && <p>{t("forms.wrong.none")}</p>}
    </div>
  );
}

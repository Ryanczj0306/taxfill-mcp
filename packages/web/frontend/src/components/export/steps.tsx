import { useMemo, type ReactNode } from "react";
import { BulletList, OutsideLink, shortTitle } from "@/components/common";
import { goTo, LaterDays, Section } from "@/components/checkup/parts";
import type { Deadline } from "@/components/checkup/types";
import type { Words } from "@/components/checkup/words";
import { More as Folded } from "@/components/fields";
import { keyOr, type MessageKey, type Params } from "@/i18n";
import type { Citation } from "@/lib/api";
import { formatMoney, safeUrl } from "@/lib/format";
import { countryName } from "@/lib/places";
import type { ByHand, FilingSteps, Step } from "@/lib/forms";
import { HandEntry, handKey, handText, pageName, statementName, statementNames } from "./hand";

const PARTS = ["sign", "assemble", "pay", "mail", "beside", "keep"] as const;
/** The steps under one heading. `offer`: nobody has to, so there is nothing to tick off. */
export type Group = { id: string; title: string; steps: Step[]; hint?: string; offer?: true };
const strings = (value: unknown) => (Array.isArray(value) ? value : [value]).map(String);
type Paper = { form: string; copy: string };
type Accounts = { person: string; total: string; accounts: { bank: string; country: string; amount: string; until: string | null }[] };

/** What the person has not said yet, and the steps that hang on it. */
export type Waiting = { where: boolean; pay: boolean; deposit: boolean };
const HANGS: Record<keyof Waiting, readonly string[]> = {
  where: ["mail_to", "look_up_address", "private_delivery", "no_us_bank"],
  pay: ["mail_to", "look_up_address", "pay_online", "pay_by_check", "voucher", "no_us_bank", "enclose_payment", "private_delivery"],
  deposit: ["refund_deposit", "refund_no_account"],
};
const waits = ({ code }: Step, waiting: Waiting) => (Object.keys(HANGS) as (keyof Waiting)[]).some((what) => waiting[what] && HANGS[what].includes(code));

/** Sign, put together, pay, mail and keep. */
export function filingGroups({ t }: Words, steps: FilingSteps, waiting: Waiting): Group[] {
  const refund = !steps.pay.some(({ code }) => ["pay_online", "pay_by_check"].includes(code));
  const hint: Partial<Record<(typeof PARTS)[number], MessageKey | false>> = {
    pay: waiting.pay ? "steps.pay_waits" : waiting.deposit && "steps.refund_waits",
    mail: steps.mail.some((step) => waits(step, waiting)) && (waiting.pay ? "steps.address_waits_pay" : "steps.address_waits"),
  };
  return PARTS.filter((part) => steps[part].length > 0).map((part) => {
    const wait = hint[part];
    return {
      id: part, title: t(part === "pay" && refund ? "steps.pay.refund" : `steps.${part}`), steps: steps[part].filter((step) => !waits(step, waiting)),
      hint: wait ? t(wait) : undefined,
    };
  });
}

/** What a First-Year Choice of a couple has to wait for, and what keeps the time until then. */
const EARLY = ["wait_to_send", "ask_for_more_time"];
export const earlyGroup = ({ t }: Words, { mail }: FilingSteps): Group => ({ id: "early", title: t("steps.early"), steps: mail.filter(({ code }) => EARLY.includes(code)) });

/** The report about accounts abroad. It waits for no page of the return. */
export const besideGroup = ({ t }: Words, { beside }: FilingSteps): Group => ({ id: "beside", title: t("steps.beside"), steps: beside });

/** Of an estimate: what can still be done for the year, what to wait for, and what then. Day by day, so the last days are last. */
export function estimateGroups(words: Words, view: FilingSteps): Group[] {
  const { t } = words;
  const { mail, dates } = view;
  const early = earlyGroup(words, view);
  const [ahead, wait] = [["pay_estimated_tax"], ["wait_for_documents", "wait_for_final_forms"]].map((codes) => mail.filter(({ code }) => codes.includes(code))) as [Step[], Step[]];
  const groups: Group[] = [
    { id: "ahead", title: t("steps.ahead"), steps: ahead, offer: true },
    { id: "wait", title: t("steps.wait"), steps: wait, hint: wait.some(({ code }) => code === "wait_for_documents") ? undefined : t("steps.wait.in") },
    { id: "again", title: t("steps.again"), steps: mail.filter((step) => step.code !== "not_for_filing" && ![ahead, wait, early.steps].some((group) => group.includes(step))) },
    early,
    besideGroup(words, view),
    { id: "dates", title: t("steps.dates"), steps: dates },
  ];
  return groups.filter(({ steps, hint }) => steps.length > 0 || hint);
}

/** What is so on every return like this one. It stands with the steps, but there is nothing to do and nothing to tick off. */
const FACTS = new Set(["stays_empty"]);

/** Each heading with its steps, those that hold for some people only below the others, `children`, and the official sources
 *  once each at the end: one way for the screen and for paper. `money`: what the return comes to. */
export function StepParts({ words, groups, dates = [], money, children }: { words: Words; groups: Group[]; dates?: Step[]; money?: Money; children?: ReactNode }) {
  const { t } = words;
  const sources = useMemo(() => {
    const all = new Map<string, Citation>();
    for (const step of [...dates, ...groups.flatMap(({ steps }) => steps)]) for (const c of step.citations) all.set(sourceKey(c), c);
    return [...all.values()];
  }, [groups, dates]);
  const show = { words, sources, money };
  return (
    <>
      {dates.length > 0 && (
        <Section id="steps-dates" title={t("steps.dates")}>
          <StepList {...show} steps={dates} />
        </Section>
      )}
      {groups.map(({ id, title, steps, hint, offer }, i) => {
        const always = steps.filter(({ code, needed }) => needed || offer || FACTS.has(code));
        const maybe = steps.filter((step) => !always.includes(step));
        return (
          <Section key={id} id={`steps-${id}`} title={`${i + 1}. ${title}`}>
            {hint && <p className="border-l-2 border-accent pl-4 font-medium">{hint}</p>}
            {always.length > 0 && <StepList {...show} steps={always} tick={!offer} />}
            {maybe.length > 0 && (
              <div className="space-y-3">
                <h3 className="text-small font-semibold text-muted">{t("steps.if")}</h3>
                <StepList {...show} steps={maybe} />
              </div>
            )}
          </Section>
        );
      })}
      {children}
      {sources.length > 0 && (
        <Section id="steps-sources" title={t("steps.sources")}>
          <ol className="list-decimal space-y-1 pl-6 text-fine text-muted print:space-y-0">
            {sources.map((c, i) => {
              const url = safeUrl(c.url);
              const title = <span lang="en" className="wrap-anywhere">{shortTitle(c.title)}</span>;
              return (
                <li key={c.url + c.title} id={sourceId(i)} tabIndex={-1} className="outline-none">
                  {url ? <OutsideLink url={url}>{title}</OutsideLink> : title}
                </li>
              );
            })}
          </ol>
        </Section>
      )}
    </>
  );
}
/** Two passages of one document that go by the same name here are one source. */
const sourceKey = (c: Citation) => c.url + shortTitle(c.title);
const sourceId = (i: number) => `steps-source-${i + 1}`;

/** Undefined: neither, or not the matter here. */
export type Money = "refund" | "owed" | undefined;
type Show = { words: Words; sources: Citation[]; money: Money };
function StepList({ steps, tick = false, ...show }: Show & { steps: Step[]; tick?: boolean }) {
  return (
    <ul className="space-y-4 print:space-y-2">
      {steps.map((step, i) => (
        <li key={step.code + i} className="flex max-w-[42rem] gap-3 border-l-2 border-line pl-4 print:border-0 print:pl-0">
          {/* Something to tick off on paper. */}
          {tick && !FACTS.has(step.code) && <span aria-hidden="true" className="mt-0.5 hidden size-4 shrink-0 border border-ink print:block" />}
          <div className="min-w-0 flex-1 space-y-1.5 print:space-y-0.5">
            <OneStep {...show} step={step} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** The address behind a step, where it is more than a page to read. */
const LINKS: Record<string, MessageKey> = { form_8938: "steps.8938.form", fbar: "steps.fbar.site", fbar_look_again: "steps.fbar.site" };

function OneStep({ words, sources, money, step }: Show & { step: Step }) {
  const { t } = words;
  const { params, citations } = step;
  const numbers = [...new Set(citations.map((c) => sources.findIndex((s) => sourceKey(s) === sourceKey(c)) + 1))].filter((n) => n > 0);
  const listed = numbers.join(t("list.separator"));
  const url = typeof params.url === "string" ? safeUrl(params.url) : undefined;
  return (
    <>
      <p>
        {stepText(words, step)}
        {/* On paper the number of the source stands behind the sentence. */}
        {numbers.length > 0 && <span aria-hidden="true" className="hidden text-fine text-muted print:inline">{` [${listed}]`}</span>}
      </p>
      <More words={words} step={step} />
      {remarks(step, money).map(([key, value]) => (
        <p key={key} className="text-small">
          {t(key, value ?? inWords(words, step))}
        </p>
      ))}
      <MoreTime words={words} step={step} />
      {url && (
        <p className="text-small">
          <OutsideLink url={url}>{t(LINKS[step.code] ?? "steps.link")}</OutsideLink>
        </p>
      )}
      {numbers.length > 0 && (
        <button type="button" className="min-h-6 text-fine text-muted underline underline-offset-2 hover:text-ink" onClick={() => goTo(sourceId(numbers[0]! - 1))}>
          {t("steps.source", { numbers: listed })}
        </button>
      )}
    </>
  );
}

/** A day that is over in the usual case says at once who still has time. One that is ahead is the day to act by, and the
 *  others fold away. */
function MoreTime({ words, step: { code, params } }: { words: Words; step: Step }) {
  const { t } = words;
  const later = (params.later ?? []) as Deadline["later"];
  if (params.unsure === true) return <LaterDays words={words} later={later} />;
  const charges = code === "late_charges" || code === "amended_charges";
  const fold = later.filter(({ why }) => !charges || why !== "disaster");
  // Before the return is due, the steps beside it name each day.
  if (fold.length === 0 || !(charges || code.startsWith("refund_claim"))) return null;
  return (
    <div className="screen-only">
      <Folded summary={t("steps.later")}>
        <LaterDays words={words} later={fold} />
      </Folded>
    </div>
  );
}

/** What follows from the params that only say yes or no. */
function remarks({ code, params }: Step, money: Money): [MessageKey, Params?][] {
  const said: [MessageKey, Params?][] = [];
  if (params.no_wages === true) said.push(["steps.no_wages"]);
  if (params.if_on_time === true) said.push(["steps.if_on_time"]);
  if (params.weekend === true) said.push(["steps.weekend"]);
  if (params.passed === true) said.push([code === "return_due" && money ? `steps.passed.${money}` : "steps.passed"]);
  if (params.unsure === true) said.push(["results.dates.unsure"]);
  if (params.with_payment === true) said.push(["steps.with_payment"]);
  if (params.post_only === true) said.push(["steps.post_only"]);
  if (params.tax != null) said.push(["steps.extension_tax"]);
  if (typeof params.mailed_in === "number") said.push(["steps.mailed_in", { year: params.mailed_in }]);
  if (code === "late_charges" || code === "amended_charges") {
    if (typeof params.extended === "string") said.push(["steps.charges.extended"]);
    if (typeof params.abroad === "string") said.push(["steps.charges.abroad"]);
    if (params.disaster === true || (params.later as Deadline["later"]).some(({ why }) => why === "disaster"))
      said.push([code === "late_charges" ? "steps.charges.disaster" : "deadline.interest_from.disaster"]);
  }
  if (code === "envelope" && params.amended === true) said.push(["steps.one_envelope"]);
  if (code === "state_return" && params.amended === true) said.push(["steps.state_amended"]);
  if (code === "proof_of_mailing" && params.foreign === true) said.push(["steps.foreign_postmark"]);
  if (typeof params.most_months === "number") said.push(["steps.most_months", { months: params.most_months }]);
  return said;
}

const DATES = new Set(["date", "by", "ask_by", "extended", "abroad", "due", "counted_from", "since", "pay_by", "file_by", "day", "until"]);
const AMOUNTS = new Set(["amount", "minimum", "high_income", "tax", "paid", "to_pay", "highest", "year_end", "total"]);

/** What comes with a step, its codes, days and amounts in words. */
function inWords(words: Words, { code, params }: Step): Params {
  const { t } = words;
  const say = (name: string, value: unknown): string => {
    if (name === "form" || name === "forms") return words.join(strings(value).map(words.form));
    if (name === "statement") return statementName(words, String(value));
    if (name === "usual_weeks" && Array.isArray(value)) return t("steps.range", { from: value[0], to: value[1] });
    if (DATES.has(name)) return words.day(value);
    if (AMOUNTS.has(name)) return formatMoney(String(value));
    if (name === "later") return "";
    const named = (item: string) => keyOr(`step_value.${code}.${name}.${item}`, keyOr(`step_value.${name}.${item}`, "code.other"));
    return words.join(strings(value).map((item) => (named(item) === "code.other" ? item : t(named(item)))));
  };
  return Object.fromEntries(Object.entries(params).filter(([, value]) => value != null).map(([name, value]) => [name, say(name, value)]));
}

/** The sentence of a step. */
export function stepText(words: Words, step: Step): string {
  if (step.code === "sign_by_hand" && strings(step.params.people).length > 1) return words.t("steps.sign_both", inWords(words, step));
  // The application for a number goes along for sure, or nobody knows the day yet.
  if (step.code === "with_form_w7" && step.needed) return words.t("steps.with_form_w7");
  const key = step.code === "wait_to_send" && step.params.day == null ? "steps.wait_unknown"
    : step.code === "first_year_choice_late" && step.params.extended ? "steps.late_choice_unless_extended" : keyOr(`paper_step.${step.code}`, "code.other");
  return words.t(key, key === "code.other" ? { code: step.code } : { next: words.year + 1, ...inWords(words, step) });
}

/** What a step lists: the pages in their order, papers to attach or to wait for, an address, ways to pay, what to keep. */
function More({ words, step }: { words: Words; step: Step }) {
  const { t, year } = words;
  const { code, params } = step;
  const paper = ({ form, copy }: Paper) => t("steps.copy", { form, copy });
  const ways = params.ways === undefined ? [] : strings(params.ways).map((way) => t(keyOr(`step_value.ways.${way}`, "code.other"), { code: way }));
  switch (code) {
    case "stack": {
      const own = params.by_hand as (Pick<ByHand, "code" | "params"> & { before: string | null })[];
      const added = (before: string | null) => own.filter((entry) => entry.before === before).map((entry) => t("steps.own_page", { text: handText(words, entry) }));
      const sheets = strings(params.sheets).flatMap((key) => [...added(key), pageName(words, key)]);
      const statements = statementNames(words, strings(params.statements)).map((name) => t("steps.statement_page", { name }));
      return (
        <ol className="list-decimal space-y-1 pl-6 print:columns-2 print:gap-x-10 print:space-y-0">
          {[...sheets, ...added(null), ...statements].map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ol>
      );
    }
    case "write_by_hand":
      return (
        <ul className="space-y-2">
          {(params.places as ByHand[]).map((entry) => (
            <li key={handKey(entry)} className="print:break-inside-avoid">
              <HandEntry words={words} entry={entry} tick />
            </li>
          ))}
        </ul>
      );
    case "attach_income_forms": {
      const [front, kept, extra] = [params.front as Paper[], params.not_needed as Paper[], params.if_any as Paper[]];
      return (
        <>
          {front.length > 0 && <BulletList items={front.map(paper)} />}
          {extra.length > 0 && <p>{t("steps.if_any", { forms: words.join(extra.map(paper)) })}</p>}
          {kept.length > 0 && <p>{t("steps.not_needed", { forms: words.join(kept.map(({ form }) => form)) })}</p>}
        </>
      );
    }
    case "mail_to":
    case "with_form_w7":
      return (
        <address lang="en" className="w-fit rounded-xl border border-field px-4 py-3 font-semibold not-italic">
          {strings(params.address).map((line) => (
            <span key={line} className="block">
              {line}
            </span>
          ))}
        </address>
      );
    case "pay_online":
      return <BulletList items={ways} />;
    case "pay_estimated_tax": {
      const said = { ...inWords(words, step), before: year - 1 };
      const form = typeof params.voucher_url === "string" ? safeUrl(params.voucher_url) : undefined;
      return (
        <>
          <p>{t("steps.ahead.none")}</p>
          <BulletList items={(["small", "this_year", "last_year"] as const).map((why) => t(`steps.ahead.none.${why}`, said))} />
          <p>{t("steps.ahead.how", said)}</p>
          <BulletList items={[...ways, t("steps.ahead.voucher", said)]} />
          <p className="text-small">{t("steps.ahead.direct_pay")}</p>
          {form && (
            <p className="text-small">
              <OutsideLink url={form}>{t("steps.ahead.form", said)}</OutsideLink>
            </p>
          )}
        </>
      );
    }
    case "wait_for_documents":
      return (
        <ul className="space-y-1.5">
          {(params.documents as { form: string; payer: string | null; by: string; passed: boolean }[]).map(({ form, payer, by, passed }, i) => (
            <li key={i} className="flex gap-3">
              <span aria-hidden="true" className="mt-[0.7em] size-1.5 shrink-0 rounded-full bg-accent" />
              <span>
                <span className="font-medium">{t(payer ? "steps.wait.paper" : "steps.wait.paper_unnamed", { form, payer: payer ?? "", date: words.day(by) })}</span>
                {passed && <span className="block text-small">{t("steps.wait.passed")}</span>}
              </span>
            </li>
          ))}
        </ul>
      );
    case "form_8938": {
      const said = inWords(words, step);
      const how = safeUrl(String(params.instructions));
      return (
        <>
          <p>{t(params.year_end == null ? "steps.8938.values.open" : params.at_least === true ? "steps.8938.values.at_least" : "steps.8938.values", said)}</p>
          <p>{t("steps.8938.asks", said)}</p>
          {how && (
            <p className="text-small">
              <OutsideLink url={how}>{t("steps.8938.instructions")}</OutsideLink>
            </p>
          )}
        </>
      );
    }
    case "fbar": {
      const lists = params.accounts as Accounts[];
      const several = params.each === true || lists.some(({ person }) => person !== "taxpayer");
      return (
        <>
          <p>{t("steps.fbar.what")}</p>
          {params.each === true && <p>{t("steps.fbar.each")}</p>}
          {params.child === true && <p>{t("steps.fbar.child")}</p>}
          {params.amended === true && <p>{t("steps.fbar.amended", { year })}</p>}
          {lists.length === 0 && <p>{t("steps.fbar.no_list")}</p>}
          {lists.map(({ person, total, accounts }) => (
            <div key={person} className="space-y-1.5 print:break-inside-avoid">
              <p>{t(several ? "steps.fbar.list_of" : "steps.fbar.list", { person: words.person(person), year, total: formatMoney(total) })}</p>
              <BulletList items={accounts.map(({ bank, country, amount, until }) => t("answer.pair", { name: t(until ? "steps.fbar.deposit" : "steps.fbar.account", { bank, country: countryName(words.locale, country), day: until ? words.day(until) : "" }), value: formatMoney(amount) }))} />
            </div>
          ))}
          <p>{t("steps.fbar.keep")}</p>
        </>
      );
    }
    case "keep_copy":
      return <BulletList items={strings(params.what).map((what) => t(keyOr(`step_value.keep_copy.what.${what}`, "code.other"), { code: what }))} />;
    default:
      return null;
  }
}

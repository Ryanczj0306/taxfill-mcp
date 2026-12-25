import { useMemo } from "react";
import { BulletList, OutsideLink, shortTitle } from "@/components/common";
import { goTo, Section } from "@/components/checkup/parts";
import type { Words } from "@/components/checkup/words";
import { keyOr, type MessageKey, type Params } from "@/i18n";
import { formKey } from "@/i18n/lines";
import type { Citation } from "@/lib/api";
import { formatMoney, safeUrl } from "@/lib/format";
import type { ByHand, FilingSteps, Step } from "@/lib/forms";
import { handText, statementName } from "./hand";

const PARTS = ["sign", "assemble", "pay", "mail", "keep"] as const;
const strings = (value: unknown) => (Array.isArray(value) ? value : [value]).map(String);
type Paper = { form: string; copy: string };

/** What the person has not said yet, and the steps that hang on it. */
export type Waiting = { where: boolean; pay: boolean; deposit: boolean };
const HANGS: Record<keyof Waiting, readonly string[]> = {
  where: ["mail_to", "look_up_address", "private_delivery", "no_us_bank"],
  pay: ["mail_to", "look_up_address", "pay_online", "pay_by_check", "voucher", "no_us_bank", "enclose_payment", "private_delivery"],
  deposit: ["refund_deposit", "refund_no_account"],
};
const waits = ({ code }: Step, waiting: Waiting) => (Object.keys(HANGS) as (keyof Waiting)[]).some((what) => waiting[what] && HANGS[what].includes(code));

/** Sign, put together, pay, mail and keep, each with its steps, those that hold for some people only below the others, and
 *  the official sources once each at the end: one way for the screen and for paper. */
export function StepParts({ words, steps, waiting }: { words: Words; steps: FilingSteps; waiting: Waiting }) {
  const { t } = words;
  const sources = useMemo(() => {
    const all = new Map<string, Citation>();
    for (const part of ["dates", ...PARTS] as const) for (const step of steps[part]) for (const c of step.citations) all.set(sourceKey(c), c);
    return [...all.values()];
  }, [steps]);
  const show = { words, sources };
  const refund = !steps.pay.some(({ code }) => ["pay_online", "pay_by_check"].includes(code));
  const hint: Partial<Record<(typeof PARTS)[number], MessageKey | false>> = {
    pay: waiting.pay ? "steps.pay_waits" : waiting.deposit && "steps.refund_waits",
    mail: (waiting.where || waiting.pay) && (waiting.pay ? "steps.address_waits_pay" : "steps.address_waits"),
  };
  return (
    <>
      {steps.dates.length > 0 && (
        <Section id="steps-dates" title={t("steps.dates")}>
          <StepList {...show} steps={steps.dates} />
        </Section>
      )}
      {PARTS.filter((part) => steps[part].length > 0).map((part, i) => {
        const shown = steps[part].filter((step) => !waits(step, waiting));
        const wait = hint[part];
        const always = shown.filter(({ needed }) => needed);
        const maybe = shown.filter(({ needed }) => !needed);
        return (
          <Section key={part} id={`steps-${part}`} title={`${i + 1}. ${t(part === "pay" && refund ? "steps.pay.refund" : `steps.${part}`)}`}>
            {wait && <p className="border-l-2 border-accent pl-4 font-medium">{t(wait)}</p>}
            {always.length > 0 && <StepList {...show} steps={always} tick />}
            {maybe.length > 0 && (
              <div className="space-y-3">
                <h3 className="text-small font-semibold text-muted">{t("steps.if")}</h3>
                <StepList {...show} steps={maybe} />
              </div>
            )}
          </Section>
        );
      })}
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

type Show = { words: Words; sources: Citation[] };
function StepList({ steps, tick = false, ...show }: Show & { steps: Step[]; tick?: boolean }) {
  return (
    <ul className="space-y-4 print:space-y-2">
      {steps.map((step, i) => (
        <li key={step.code + i} className="flex max-w-[42rem] gap-3 border-l-2 border-line pl-4 print:border-0 print:pl-0">
          {/* Something to tick off on paper. */}
          {tick && <span aria-hidden="true" className="mt-0.5 hidden size-4 shrink-0 border border-ink print:block" />}
          <div className="min-w-0 flex-1 space-y-1.5 print:space-y-0.5">
            <OneStep {...show} step={step} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function OneStep({ words, sources, step }: Show & { step: Step }) {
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
      {remarks(step).map(([key, value]) => (
        <p key={key} className="text-small">
          {t(key, value)}
        </p>
      ))}
      {url && (
        <p className="text-small">
          <OutsideLink url={url}>{t("steps.link")}</OutsideLink>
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

/** What follows from the params that only say yes or no. */
function remarks({ code, params }: Step): [MessageKey, Params?][] {
  const said: [MessageKey, Params?][] = [];
  if (params.no_wages === true) said.push(["steps.no_wages"]);
  if (params.if_on_time === true) said.push(["steps.if_on_time"]);
  if (params.unless_extended === true) said.push(["steps.unless_extended"]);
  if (params.passed === true) said.push(["steps.passed"]);
  if (params.with_payment === true) said.push(["steps.with_payment"]);
  if (params.post_only === true) said.push(["steps.post_only"]);
  if (typeof params.mailed_in === "number") said.push(["steps.mailed_in", { year: params.mailed_in }]);
  if (code === "envelope" && params.amended === true) said.push(["steps.one_envelope"]);
  if (code === "state_return" && params.amended === true) said.push(["steps.state_amended"]);
  if (code === "proof_of_mailing" && params.foreign === true) said.push(["steps.foreign_postmark"]);
  if (typeof params.most_months === "number") said.push(["steps.most_months", { months: params.most_months }]);
  return said;
}

const DATES = new Set(["date", "ask_by", "later", "counted_from", "since"]);
const AMOUNTS = new Set(["amount", "minimum"]);

/** The sentence of a step, its codes and amounts in words. */
export function stepText(words: Words, { code, params }: Step): string {
  const { t } = words;
  const say = (name: string, value: unknown): string => {
    if (name === "form" || name === "forms") return words.join(strings(value).map(words.form));
    if (name === "statement") return statementName(words, String(value));
    if (name === "usual_weeks" && Array.isArray(value)) return t("steps.range", { from: value[0], to: value[1] });
    if (DATES.has(name)) return words.day(value);
    if (AMOUNTS.has(name)) return formatMoney(String(value));
    const named = (item: string) => keyOr(`step_value.${code}.${name}.${item}`, keyOr(`step_value.${name}.${item}`, "code.other"));
    return words.join(strings(value).map((item) => (named(item) === "code.other" ? item : t(named(item)))));
  };
  const key = keyOr(`paper_step.${code}`, "code.other");
  if (key === "code.other") return t(key, { code });
  return t(key, Object.fromEntries(Object.entries(params).filter(([, value]) => value != null).map(([name, value]) => [name, say(name, value)])));
}

/** What a step lists: the pages in their order, papers to attach, an address, ways to pay, what to keep. */
function More({ words, step: { code, params } }: { words: Words; step: Step }) {
  const { t } = words;
  const paper = ({ form, copy }: Paper) => t("steps.copy", { form, copy });
  switch (code) {
    case "stack": {
      const sheets = strings(params.sheets).map((key) => {
        const copy = formKey(key) === key ? undefined : /_(\d+)$/.exec(key)?.[1];
        return copy ? `${words.form(key)} (${copy})` : words.form(key);
      });
      const own = (params.by_hand as Pick<ByHand, "code" | "params">[]).map((entry) => t("steps.own_page", { text: handText(words, entry) }));
      const statements = strings(params.statements).map((name) => t("steps.statement_page", { name: statementName(words, name) }));
      return (
        <ol className="list-decimal space-y-1 pl-6 print:columns-2 print:gap-x-10 print:space-y-0">
          {[...sheets, ...own, ...statements].map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ol>
      );
    }
    case "attach_income_forms": {
      const extra = params.if_withheld as Paper[];
      return (
        <>
          <BulletList items={(params.front as Paper[]).map(paper)} />
          {extra.length > 0 && <p>{t("steps.if_withheld", { forms: words.join(extra.map(paper)) })}</p>}
          {params.only_changes === true && <p>{t("steps.only_changes")}</p>}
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
      return <BulletList items={strings(params.ways).map((way) => t(keyOr(`step_value.ways.${way}`, "code.other"), { code: way }))} />;
    case "keep_copy":
      return <BulletList items={strings(params.what).map((what) => t(keyOr(`step_value.keep_copy.what.${what}`, "code.other"), { code: what }))} />;
    default:
      return null;
  }
}

import { ChevronDown } from "lucide-react";
import { useMemo, useState } from "react";
import { keyOf, linesOf, Step, type Computed } from "@/components/checkup/difference";
import type { Words } from "@/components/checkup/words";
import { Sources } from "@/components/common";
import type { CalculationView } from "@/lib/forms";
import { isZero } from "@/lib/format";
import { cn } from "@/lib/utils";
import { mainForm, stepsOf } from "./steps";

type Figures = NonNullable<CalculationView["computed"]>;

/** From the income to the result, a row for each step. It opens to the lines of the form, and a line to how it was made. */
export function StepList({ words, computed }: { words: Words; computed: Figures }) {
  const { t } = words;
  const steps = useMemo(() => stepsOf(computed), [computed]);
  const lines = useMemo(() => linesOf({ computed } as Parameters<typeof linesOf>[0]), [computed]);
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const toggle = (id: string) =>
    setOpened((before) => {
      const next = new Set(before);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  const main = mainForm(computed);
  const { kind, amount } = computed.outcome;
  const exempt = lines.get(`${main}.1k`)?.amount;
  const exemption = exempt !== undefined && !isZero(exempt) && t("calc.step.income.exempt", { amount: words.money(exempt) });
  return (
    <ol className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
      {exemption && !steps.some(({ id }) => id === "income") && <li className="px-4 py-3.5 text-small sm:px-5">{exemption}</li>}
      {steps.map((step) => {
        const open = opened.has(step.id);
        const id = `step-${step.id}`;
        return (
          <li key={step.id}>
            <h3>
              <button
                type="button"
                aria-expanded={open}
                aria-controls={open ? `${id}-panel` : undefined}
                aria-describedby={`${id}-about`}
                onClick={() => toggle(step.id)}
                className="grid w-full grid-cols-[minmax(0,1fr)_auto_auto] items-baseline gap-x-3 px-4 pt-3.5 text-left -outline-offset-2 hover:underline hover:underline-offset-4 sm:px-5"
              >
                <span className="font-semibold">{t(`calc.step.${step.id}`)}</span>
                <span className={cn("text-right tabular-nums", step.id === "taxable" && "font-semibold")}>
                  {step.sign === "+" ? words.money(step.amount, { sign: true }) : words.money(step.sign === "-" ? `-${step.amount}` : step.amount)}
                </span>
                <ChevronDown aria-hidden="true" className={cn("size-5 self-center text-accent transition-transform", open && "rotate-180")} />
              </button>
            </h3>
            <p id={`${id}-about`} className="max-w-[38rem] px-4 pb-3.5 text-small text-muted sm:px-5">
              {t(step.id === "other" && main === "f1040nr" && lines.has("f1040nr.23a") ? "calc.step.other.about.nonresident" : `calc.step.${step.id}.about`)}
            </p>
            {step.id === "income" && exemption && <p className="max-w-[38rem] px-4 pb-3.5 text-small sm:px-5">{exemption}</p>}
            {open && (
              <ul id={`${id}-panel`} className="divide-y divide-line border-t border-line bg-sunken px-4 text-small sm:px-5">
                {step.lines.map((line) => (
                  <Line key={line} words={words} computed={lines} at={{ form: main, line }} />
                ))}
              </ul>
            )}
          </li>
        );
      })}
      <li className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3 bg-accent-soft px-4 py-3.5 font-semibold sm:px-5">
        <h3>{t(`calc.result.${kind}`)}</h3>
        <p className="text-right text-lead tabular-nums">{words.money(amount)}</p>
      </li>
    </ol>
  );
}

/** One line of the form in words, its number behind, and what it is made of. */
function Line({ words, computed, at }: { words: Words; computed: Computed; at: { form: string; line: string } }) {
  const { t } = words;
  const line = computed.get(keyOf(at));
  if (!line) return null;
  const text = (
    <span className="grid flex-1 grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-3">
      <span>
        {line.source?.op === "wages_less_treaty_exemption" ? t("line.any.1a.less_treaty") : (words.name(at) ?? t("line.other"))}
        <span className="block text-fine text-muted">{words.place(at)}</span>
      </span>
      <span className="tabular-nums">{words.amount(at, line.amount)}</span>
    </span>
  );
  if (!line.source) return <li className="flex py-2.5">{text}</li>;
  return (
    <li>
      <details className="group/line">
        <summary className="flex min-h-11 list-none items-center gap-2 py-2.5 [&::-webkit-details-marker]:hidden">
          <ChevronDown aria-hidden="true" className="size-4 shrink-0 text-accent transition-transform group-open/line:rotate-180" />
          {text}
        </summary>
        <div className="space-y-2 pb-4 pl-6">
          <Step words={words} computed={computed} source={line.source} depth={1} />
          {line.source.citations.length > 0 ? <Sources citations={line.source.citations} /> : line.source.kind === "calculation" && <p className="text-muted">{t("results.steps.printed")}</p>}
        </div>
      </details>
    </li>
  );
}

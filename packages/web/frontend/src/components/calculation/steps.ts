import type { CalculationView } from "@/lib/forms";
import { isZero } from "@/lib/format";

type Computed = NonNullable<CalculationView["computed"]>;
export type StepId = "income" | "adjustments" | "deduction" | "taxable" | "tax" | "credits" | "other" | "paid";
/** The way from the income to the result, by the numbers that Forms 1040 and 1040-NR have in common. `total`: the line the
 *  step comes to. `always`: shown at 0 too, because the next one starts from it. */
const STEPS: { id: StepId; from: number; to: number; total: string[]; always?: true; sign?: "-" | "+" }[] = [
  { id: "income", from: 1, to: 9, total: ["9"], always: true },
  { id: "adjustments", from: 10, to: 10, total: ["10"], sign: "-" },
  { id: "deduction", from: 12, to: 14, total: ["14"], sign: "-" },
  { id: "taxable", from: 15, to: 15, total: ["15"], always: true },
  { id: "tax", from: 16, to: 18, total: ["18"], always: true },
  { id: "credits", from: 19, to: 21, total: ["21"], sign: "-" },
  { id: "other", from: 23, to: 23, total: ["23d", "23"], sign: "+" },
  { id: "paid", from: 25, to: 33, total: ["33"], sign: "-" },
];

export const mainForm = ({ form }: Pick<Computed, "form">) => (form === "1040-NR" ? "f1040nr" : "f1040");
const numberOf = (line: string) => Number(/^\d+/.exec(line)?.[0] ?? 0);

export type CalcStep = { id: StepId; amount: string; sign?: "-" | "+"; lines: string[] };
/** The steps that this return has. A line that only repeats another one of the same form is left out: all of them are in the
 *  list below. */
export function stepsOf(computed: Computed): CalcStep[] {
  const main = mainForm(computed);
  const lines = computed.forms[main] ?? [];
  return STEPS.flatMap(({ id, from, to, total, always, sign }) => {
    const end = total.map((name) => lines.find(({ line }) => line === name)).find((found) => found !== undefined);
    if (!end || (!always && isZero(end.amount))) return [];
    const own = lines.filter(({ line, source }) => {
      const n = numberOf(line);
      return n >= from && n <= to && !(source?.op === "copy" && source.inputs.every(({ form }) => form === main));
    });
    return [{ id, amount: end.amount, sign: isZero(end.amount) ? undefined : sign, lines: (own.length > 0 ? own : [end]).map(({ line }) => line) }];
  });
}

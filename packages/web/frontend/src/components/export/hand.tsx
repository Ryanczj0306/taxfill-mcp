import type { Words } from "@/components/checkup/words";
import { Checkbox } from "@/components/fields";
import { Card } from "@/components/ui/card";
import type { ByHand, FormsView } from "@/lib/forms";
import { formatMoney } from "@/lib/format";
import { pageOf } from "./typed";

/** One entry of each code, with every place it stands at: it is said to be done by its code. */
export function handList(view: Pick<FormsView, "by_hand">): ByHand[] {
  const found = new Map<string, ByHand>();
  for (const entry of view.by_hand) {
    const before = found.get(entry.code);
    found.set(entry.code, before ? { ...before, needed: before.needed || entry.needed, at: [...before.at, ...entry.at] } : entry);
  }
  return [...found.values()];
}

/** A sheet as the page calls it: the second Form 8949 has its number, a page of our own its name. */
export function sheetName(words: Words, view: Pick<FormsView, "sheets">, key: string): string {
  const sheet = view.sheets.find((s) => s.key === key);
  if (!sheet) return statementName(words, key);
  return sheet.copy > 1 ? `${words.form(sheet.form)} (${sheet.copy})` : words.form(sheet.form);
}
export const statementName = (words: Words, code: string) => words.say("statement", { code, params: {} });

/** `line`: the number of its first place, which can be another one in the next year. */
export function handText(words: Words, { code, params, at }: Pick<ByHand, "code" | "params"> & Partial<ByHand>): string {
  const amount = typeof params.amount === "string" ? { amount: formatMoney(params.amount) } : {};
  const [place] = at ?? [];
  return words.say("by_hand", { code, params: { ...params, ...amount, ...(place && { line: place.line }) } });
}

/** "Form 1040, page 2": where to write it. */
export function handPlaces(words: Words, view: FormsView, { at, params }: ByHand): string[] {
  const { t } = words;
  return [
    ...new Set(
      at.map(({ sheet, line }) => {
        const page = typeof params.page === "number" ? params.page : (pageOf(view.blanks[sheet], line) ?? pageOf(view.cells[sheet], line));
        const form = sheetName(words, view, sheet);
        return page === undefined ? form : t("export.place", { form, page });
      }),
    ),
  ];
}

export function Hand({ words, view, done, onDone }: { words: Words; view: FormsView; done: ReadonlySet<string>; onDone: (code: string, will: boolean) => void }) {
  const { t } = words;
  const entries = handList(view);
  const said = (entry: ByHand) => (
    <>
      <p>{handText(words, entry)}</p>
      {entry.at.length > 0 && <p className="text-small text-muted">{handPlaces(words, view, entry).join(t("answer.separator"))}</p>}
    </>
  );
  return (
    <ul className="space-y-3">
      {[...entries].sort((a, b) => Number(b.needed) - Number(a.needed)).map((entry) => (
        <li key={entry.code}>
          <Card className="p-4 sm:px-5 sm:py-4">
            <div id={`hand-${entry.code}`}>{said(entry)}</div>
            {entry.needed && (
              <Checkbox
                className="mt-1 w-fit font-medium"
                label={t("export.hand.will")}
                aria-describedby={`hand-${entry.code}`}
                checked={done.has(entry.code)}
                onChange={(event) => onDone(entry.code, event.target.checked)}
              />
            )}
          </Card>
        </li>
      ))}
    </ul>
  );
}

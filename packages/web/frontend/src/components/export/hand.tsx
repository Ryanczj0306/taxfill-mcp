import type { ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Checkbox } from "@/components/fields";
import { Card } from "@/components/ui/card";
import { keyOr } from "@/i18n";
import { formKey, penName } from "@/i18n/lines";
import { lineNumber } from "@/lib/filed";
import type { ByHand, FormsView } from "@/lib/forms";
import { formatMoney } from "@/lib/format";

/** A sheet by its key alone: the second Form 8949 ("f8949_2") has its number, a page of our own its name. */
export function pageName(words: Words, key: string): string {
  if (keyOr(`statement.${key}`, "code.other") !== "code.other") return statementName(words, key);
  const copy = formKey(key) === key ? undefined : /_(\d+)$/.exec(key)?.[1];
  return copy ? `${words.form(key)} (${copy})` : words.form(key);
}
/** The same where the view says which form it is. */
export function sheetName(words: Words, view: Pick<FormsView, "sheets">, key: string): string {
  const sheet = view.sheets.find((s) => s.key === key);
  if (!sheet) return statementName(words, key);
  return sheet.copy > 1 ? `${words.form(sheet.form)} (${sheet.copy})` : words.form(sheet.form);
}
export const statementName = (words: Words, code: string) => words.say("statement", { code, params: {} });
/** Two pages with one name, one for each of a couple, are numbered as further copies of a form are. */
export const statementNames = (words: Words, codes: string[]) =>
  codes.map((code, i) => {
    const copy = codes.slice(0, i + 1).filter((one) => one === code).length;
    return copy > 1 ? `${statementName(words, code)} (${copy})` : statementName(words, code);
  });

type Entry = Pick<ByHand, "code" | "params"> & Partial<ByHand>;
/** `line`: the number of its first place, which can be another one in the next year. */
export function handText(words: Words, { code, params, at, people }: Entry): string {
  if (code === "signature" && Array.isArray(params.people) && params.people.length > 1) return words.t("export.hand.sign_both");
  if (code === "passport_number" && people?.includes("spouse")) return words.t("export.hand.passport");
  if (code === "exempt_years_statement" && Array.isArray(params.people)) return words.t("export.hand.exempt_years", { lines: words.join((params.lines as unknown[]).map(String)), people: words.join(params.people.map((who) => words.person(String(who)))) });
  if (code === "list_of_lots" && Array.isArray(params.boxes)) return params.boxes.length > 0 ? words.t("by_hand.list_of_lots", { boxes: words.join([...params.boxes].map(String).sort()) }) : words.t("export.hand.lots_nec");
  const amount = typeof params.amount === "string" ? { amount: formatMoney(params.amount) } : {};
  const [place] = at ?? [];
  return words.say("by_hand", { code, params: { ...params, ...amount, ...(place && { line: place.line }) } });
}

/** Their words do not say which lines they are about, so each line is named. */
const BY_LINE = new Set(["paper_question", "not_printed", "not_on_document", "statement_details"]);
/** What a person looks for on the paper: "School you attended (line 9)". */
function lineCalled(words: Words, sheet: string, line: string): string | undefined {
  const ours = keyOr(`statement_line.${sheet}.${line}`, keyOr(`statement_line.${line}`, "code.other"));
  if (ours !== "code.other" && keyOr(`statement.${sheet}`, "code.other") !== "code.other") return words.t(ours);
  const name = penName(words.t, sheet, line, words.year) ?? words.name({ form: sheet, line });
  const number = lineNumber(line);
  if (!name) return number ? words.t("results.line.number", { line: number }) : undefined;
  return number ? words.t("results.line", { name, line: words.t("results.line.number", { line: number }) }) : name;
}

/** The pages that an entry stands on, "Form 1040, page 2", each with the lines to fill in there where its words name none. */
export function penPlaces(words: Words, { code, at, params }: Pick<ByHand, "code" | "params" | "at">): { page: string; lines: string[] }[] {
  const { t } = words;
  const pages = new Map<string, Set<string>>();
  for (const { sheet, line, page: on } of at) {
    const form = pageName(words, sheet);
    const ours = keyOr(`statement.${sheet}`, "code.other") !== "code.other"; // a page of our own has no number
    const page = typeof params.page === "number" && !ours ? params.page : on;
    const place = page === null ? form : t("export.place", { form, page });
    const lines = pages.get(place) ?? new Set();
    const called = BY_LINE.has(code) ? lineCalled(words, sheet, line) : undefined;
    if (called) lines.add(called);
    pages.set(place, lines);
  }
  return [...pages].map(([page, lines]) => ({ page, lines: [...lines] }));
}

const Box = () => <span aria-hidden="true" className="mt-0.5 hidden size-4 shrink-0 border border-ink print:block" />;

/** What to write, and under it where. `tick`: on paper each place has a box to tick off. */
export function HandEntry({ words, entry, tick = false }: { words: Words; entry: ByHand; tick?: boolean }) {
  const { t } = words;
  const places = penPlaces(words, entry);
  const listed = places.some(({ lines }) => lines.length > 0);
  const ticked = (text: ReactNode, box: boolean) => (box ? <span className="flex gap-3"><Box /><span>{text}</span></span> : text);
  return (
    <>
      <p>{ticked(handText(words, entry), tick && !listed)}</p>
      {!listed && places.length > 0 && <p className="text-small text-muted">{places.map(({ page }) => page).join(t("answer.separator"))}</p>}
      {listed &&
        places.map(({ page, lines }) => (
          <div key={page} className="mt-1 text-small">
            <p className="text-muted">{page}</p>
            <ul className={tick ? "space-y-0.5" : "list-disc space-y-0.5 pl-5"}>
              {lines.map((line) => (
                <li key={line}>{ticked(line, tick)}</li>
              ))}
            </ul>
          </div>
        ))}
    </>
  );
}

export const handKey = ({ code, params }: Pick<ByHand, "code" | "params">) => JSON.stringify([code, params]);

/** `done`: the keys of what the person has said they will do. */
export function Hand({ words, view, done, onDone }: { words: Words; view: FormsView; done: ReadonlySet<string>; onDone: (entry: ByHand, will: boolean) => void }) {
  const { t } = words;
  return (
    <ul className="space-y-3">
      {[...view.by_hand].sort((a, b) => Number(b.needed) - Number(a.needed)).map((entry, i) => (
        <li key={handKey(entry)}>
          <Card className="p-4 sm:px-5 sm:py-4">
            <div id={`hand-${entry.code}-${i}`}>
              <HandEntry words={words} entry={entry} />
            </div>
            {entry.needed && (
              <Checkbox
                className="mt-1 w-fit font-medium"
                label={t("export.hand.will")}
                aria-describedby={`hand-${entry.code}-${i}`}
                checked={done.has(handKey(entry))}
                onChange={(event) => onDone(entry, event.target.checked)}
              />
            )}
          </Card>
        </li>
      ))}
    </ul>
  );
}

import type { Ref } from "@/components/checkup/types";
import type { Words } from "@/components/checkup/words";
import { sheetName } from "@/components/export/hand";
import { sayPaper } from "@/components/paper-questions/card";
import { sayQuestion } from "@/components/return-questions/card";
import { keyOr, type MessageKey } from "@/i18n";
import { formKey, homeOf, lineName } from "@/i18n/lines";
import type { Question, ReturnQuestion, TaxDocument } from "@/lib/api";
import { describeAnswer } from "@/lib/describe";
import { lineNumber } from "@/lib/filed";
import { type Cell, type CellValue, type FormsView, type PaperCheck } from "@/lib/forms";
import { formatCount, formatDate, formatMoney } from "@/lib/format";
import { backTo, formsPath, paperPath, withBack } from "@/lib/router";
import { questionKey } from "@/lib/text";
import { addressOf, cellAt, PART_II, split } from "./order";

export type Known = { documents: TaxDocument[]; answers: (Question | ReturnQuestion)[] };
/** One thing that a place rests on: in words, with what stands there, and where it can be corrected. */
export type Fact = { key: string; name: string; value?: string; to?: string; ref: Ref };

const isMoney = (value: unknown): value is string => typeof value === "string" && /^-?\d+(\.\d\d)?$/.test(value);
/** The lines of Form 1040-X with the columns A to C. */
const COLUMNS = /^(1|2|3|4a|4b|5|6|7|8|1[0-5]|25|27)$/;

/** The words for the places of one packet, and what stands behind each. */
export function makeFacts(words: Words, view: FormsView, known: Known) {
  const { t, id } = words;
  /** As the address has it: none for the usual one. */
  const goal = view.goal === view.goals[0] ? undefined : view.goal;
  const path = (at?: string) => formsPath(id, at, goal);

  const isNew = (form: string, line: string) => formKey(form) === "f1040x" && COLUMNS.test(line);
  /** A place in words. The third column of Form 1040-X is named too: the other two stand beside it. */
  const name = (sheet: string, line: string): string => {
    const form = view.sheets.find(({ key }) => key === sheet)?.form ?? sheet;
    const found = lineName(form, line, view.year);
    if (!found) return t("line.unnamed", { line: lineNumber(line) || line, form: words.form(form) });
    const column = found.column ?? (isNew(form, line) ? "column.f1040x.new" : undefined);
    const called = t(found.name, found.params);
    return column ? t("line.with_column", { name: called, column: t(column) }) : called;
  };
  /** "Form 1040, line 25a"; a place without a number goes by its sheet. */
  const spot = (sheet: string, line: string): string => {
    const at = words.spot({ form: view.sheets.find(({ key }) => key === sheet)?.form ?? sheet, line });
    const copy = view.sheets.find(({ key }) => key === sheet)?.copy ?? 1;
    return copy > 1 ? `${at} (${copy})` : at;
  };
  const show = (kind: Cell["kind"], held: CellValue): string =>
    kind === "amount" ? formatMoney(String(held)) : kind === "count" ? formatCount(String(held)) : kind === "box" ? t("forms.box") : String(held);
  /** A value of something else than a cell, such as a box of a document: money, a yes, a day or words. */
  const plain = (held: CellValue | null | undefined): string | undefined =>
    held == null || held === ""
      ? undefined
      : held === true
        ? t("yes")
        : isMoney(held) ? formatMoney(held) : /^\d{4}-\d\d-\d\d$/.test(String(held)) ? formatDate(String(held), words.locale) : String(held);

  const answer = (key: string): string | undefined => {
    const [person, asked = ""] = split(key);
    const q = known.answers.find((one) => one.person === person && one.id === asked);
    if (!q || q.state !== "answered" || q.value === null) return undefined;
    if (q.control === "money") return formatMoney(String(q.value));
    if (q.control === "choice" && "documents" in q) return sayQuestion(t, words, q).option(String(q.value));
    if (!("documents" in q) && (q.control === "choice" || q.control === "country")) return describeAnswer(t, q, view.year, words.locale);
    if (typeof q.value === "boolean") return t(q.value ? "yes" : "no");
    if (typeof q.value === "string" || typeof q.value === "number") return plain(q.value);
    return undefined;
  };
  /** A question of the calculator, or one that only the paper asks: those have a page of their own. */
  const ask = (key: string): { name: string; to?: string } => {
    if (key === PART_II.line) return { name: t("forms.part2.title"), to: path(addressOf(PART_II.sheet, PART_II.line)) };
    const [person, asked = ""] = split(key);
    if (person === "history") return { name: t("history.title"), to: words.link("history").to };
    const paper = keyOr(`pq.${asked}.name`, "q.other.prompt") !== "q.other.prompt" || !questionKey({ id: asked, person: "taxpayer" }, "name");
    if (!paper) return { name: words.question(key), to: words.questionLink(key).to };
    const called = sayPaper(t, words, { id: asked, person, params: {} }).name;
    return {
      name: person === "taxpayer" ? called : t("answer.pair", { name: words.person(person), value: called }),
      to: withBack(paperPath(id, key, goal), backTo("forms", goal)),
    };
  };

  /** `sheet`: the one it is read on, whose own lines need no name of their form. `filed`: a line of the return that was sent. */
  const fact = (ref: Ref, { sheet, filed = false }: { sheet?: string; filed?: boolean } = {}): Fact => {
    const key = JSON.stringify(ref);
    if (ref.document_id !== undefined) {
      const held = known.documents.find((doc) => doc.id === ref.document_id)?.boxes[ref.box ?? ""];
      return { key, ref, name: words.paperBox(ref), value: plain(held === false ? undefined : held), to: words.paperPath(ref.document_id) };
    }
    if (ref.question !== undefined) return { key, ref, value: answer(ref.question), ...ask(ref.question) };
    const { form = "", line = "" } = ref;
    if (filed) return { key, ref, name: words.short(ref), to: words.linesLink([{ form, line }]).to };
    const cell = cellAt(view, ref);
    const number = lineNumber(line);
    const called = name(form, line);
    const at = form === sheet ? t("results.line.number", { line: number }) : spot(form, line);
    return { key, ref, name: number ? t("results.line", { name: called, line: at }) : called, value: cell ? show(cell.kind, cell.value) : t("forms.blank"), to: cell && path(addressOf(form, line)) };
  };

  const title = (sheet: string) => sheetName(words, view, sheet);

  /** Its place on the forms of 2025, whose numbers the notes and sentences on a line go by. */
  const home = (sheet: string, line: string) => homeOf(view.sheets.find(({ key }) => key === sheet)?.form ?? sheet, line, view.year);
  /** A sentence on what a line is, for those that matter most. */
  const about = (sheet: string, line: string, op: string): MessageKey | undefined => {
    const [form, number = ""] = split(home(sheet, line));
    const side = form === "f1040x" ? (/\.(original|net_change)$/.exec(line)?.[1] ?? (isNew(form, line) ? "new" : line)) : number;
    const main = /^f1040(nr)?$/.test(form) ? number : "";
    const key =
      op === "projected_from_paystub" ? keyOr(`about.paystub.${main}`, "line.other") : keyOr(`about.${form}.${side}`, keyOr(`about.main.${main}`, "line.other"));
    return key === "line.other" ? undefined : key;
  };

  /** What a check found, for a reader. */
  const check = ({ part, form, lines, relation }: PaperCheck): string => {
    const said =
      part === "relations" && relation
        ? t("check.relations", { relation: words.relation(relation, form) })
        : t(part === "relations" ? "check.relations.plain" : keyOr(`check.${part}`, "check.relations.plain"));
    const places = lines.map((line) => (lineNumber(line) ? spot(form, line) : name(form, line)));
    return words.sentences([said, ...(places.length > 0 ? [t("check.lines", { lines: words.several(places) })] : [])]);
  };

  /** What could not be checked: no word of blame, only which lines. */
  const unchecked = ({ part, form, lines, relation }: PaperCheck): string =>
    t("answer.pair", { name: title(form), value: relation && part === "relations" ? words.relation(relation, form) : words.several(lines.map((line) => name(form, line))) });

  return { ...words, words, view, goal, path, title, at: spot, called: name, home, show, plain, fact, ask, about, check, unchecked };
}
export type Facts = ReturnType<typeof makeFacts>;

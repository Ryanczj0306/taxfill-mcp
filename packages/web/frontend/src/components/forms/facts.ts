import type { Ref } from "@/components/checkup/types";
import type { Words } from "@/components/checkup/words";
import { detailWhose } from "@/components/export/details";
import { sheetName } from "@/components/export/hand";
import { sayPaper } from "@/components/paper-questions/card";
import { keyOr } from "@/i18n";
import { formKey, homeOf, lineName } from "@/i18n/lines";
import type { TaxDocument } from "@/lib/api";
import { lineNumber } from "@/lib/filed";
import { type Cell, type CellValue, type FormsView, type PaperCheck } from "@/lib/forms";
import { formatCount, formatDate, formatMoney } from "@/lib/format";
import { printMoney } from "@/lib/money";
import { isAbroad } from "@/lib/paper";
import { countryName } from "@/lib/places";
import { backTo, formsPath, paperPath, withBack } from "@/lib/router";
import { questionKey } from "@/lib/text";
import { addressOf, cellAt, PART_II, split } from "./order";

/** One thing that a place rests on: in words, with what stands there, and where it can be corrected. */
export type Fact = { key: string; name: string; value?: string; to?: string; ref: Ref };

const isMoney = (value: unknown): value is string => typeof value === "string" && /^-?\d+(\.\d\d)?$/.test(value);
/** The lines of Form 1040-X with the columns A to C. */
const COLUMNS = /^(1|2|3|4a|4b|5|6|7|8|1[0-5]|25|27)$/;

/** The parts of an answer that are a visa or a status. */
const STATUS = new Set(["status", "visa", "before", "after", "visa_on_last_day"]);
/** Numbers of shares, which are saved like amounts. */
const NUMBERS = new Set(["share_count", "share_split"]);

/** The words for the places of one packet, and what stands behind each. */
export function makeFacts(words: Words, view: FormsView, documents: TaxDocument[]) {
  const { t, id } = words;
  /** As the address has it: none for the usual one. */
  const goal = view.goal === view.goals[0] ? undefined : view.goal;
  const path = (at?: string) => formsPath(id, at, goal);

  const isNew = (form: string, line: string) => formKey(form) === "f1040x" && COLUMNS.test(line);
  const sheetAt = (sheet: string) => view.sheets.find(({ key }) => key === sheet);
  /** The number printed on a page: a further copy can be page 2 alone. */
  const pageNo = (sheet: string, page: number) => sheetAt(sheet)?.numbers[page - 1] ?? page;
  /** The name from the questionnaire, or what the person is to the reader. */
  const personName = (who: string) => view.names[who] ?? words.person(who);
  /** Of several copies for several people, each says whose it is. */
  const whose = (sheet: string, called: string) => {
    const at = sheetAt(sheet);
    const who = at?.people[""];
    return who && view.sheets.filter(({ form }) => form === at.form).length > 1 ? t("forms.sheet.whose", { form: called, name: personName(who) }) : called;
  };
  const title = (sheet: string) => whose(sheet, sheetName(words, view, sheet));

  /** A place in words. The third column of Form 1040-X is named too: the other two stand beside it. */
  const name = (sheet: string, line: string): string => {
    if (cellAt(view, { form: sheet, line })?.source.op === "wages_less_treaty_exemption") return t("line.any.1a.less_treaty");
    const form = sheetAt(sheet)?.form ?? sheet;
    const found = lineName(form, line, view.year);
    if (!found) return t("line.unnamed", { line: lineNumber(line) || line, form: words.form(form) });
    const column = found.column ?? (isNew(form, line) ? "column.f1040x.new" : undefined);
    // "Dependent 1: relationship to you" says who that is, where the questionnaire has a name.
    const who = view.names[sheetAt(sheet)?.people[split(line)[0]] ?? ""];
    const called = who ? t(found.name, found.params).replace(/^[^:：]+(?=[:：])/, () => who) : t(found.name, found.params);
    return column ? t("line.with_column", { name: called, column: t(column) }) : called;
  };
  /** "Form 1040, line 25a"; a place without a number goes by its sheet. */
  const spot = (sheet: string, line: string): string => words.spot({ form: sheetAt(sheet) ? title(sheet) : sheet, line });
  const show = (kind: Cell["kind"], held: CellValue): string =>
    kind === "amount" ? formatMoney(String(held)) : kind === "count" ? formatCount(String(held)) : kind === "box" ? t("forms.box") : String(held);
  /** A value of something else than a cell, such as a box of a document: money, a yes, a day or words. */
  const plain = (held: CellValue | null | undefined): string | undefined =>
    held == null || held === ""
      ? undefined
      : held === true
        ? t("yes")
        : isMoney(held) ? formatMoney(held) : /^\d{4}-\d\d-\d\d$/.test(String(held)) ? formatDate(String(held), words.locale) : String(held);

  /** An answer in a few words, whatever its question. `asked`: the question, or the part of an answer. */
  const inWords = (asked: string, held: unknown): string | undefined => {
    if (held == null || held === "") return undefined;
    if (typeof held === "boolean") return t(held ? "yes" : "no");
    const option = (code: string) => questionKey({ id: asked, person: "taxpayer" }, `option.${code.toLowerCase().replaceAll(" ", "_")}`);
    if (Array.isArray(held))
      return held.length === 0 ? t("no") : words.several(held.map((row: unknown) => {
        if (typeof row !== "object" || row === null) return inWords(asked, row) ?? "";
        const { start, end, status, article, months, day, shares } = row as Record<string, string | null>;
        if (day && shares) return t("lots.lot", { day: words.day(day), shares });
        if (article && months != null) return t("answer.pair", { name: t("paper.months_for", { which: article }), value: months });
        if (start) return t("answer.pair", { name: words.visa(String(status)), value: words.span({ start, end: end ?? null }) });
        return words.join(Object.entries(row).flatMap(([part, value]) => {
          if (typeof value === "boolean") return [];
          const column = typeof value === "number" && part !== "year" ? keyOr(`pq.${asked}.column.${part}`, "q.other.prompt") : "q.other.prompt";
          return column === "q.other.prompt" ? (inWords(part, value) ?? []) : t("answer.pair", { name: t(column), value: value as number });
        }));
      }));
    if (typeof held === "object") {
      const days = (held as { days?: Record<string, number> }).days;
      if (days) return words.several(Object.entries(days).reverse().map(([year, n]) => t("answer.pair", { name: year, value: t("presence.days", { days: n }) })));
      return words.several(Object.entries(held).map(([item, value]) => t("answer.pair", { name: t(option(item) ?? "form.other"), value: inWords(item, value) ?? "" })));
    }
    const text = String(held);
    const chosen = option(text);
    if (chosen) return t(chosen, { year: view.year, next: view.year + 1 });
    if (STATUS.has(asked)) return words.visa(text);
    if (/^[A-Z]{2}$/.test(text)) return countryName(words.locale, text);
    if (NUMBERS.has(asked)) return text.replace(/\.0+$/, "");
    if (/^-?\d+\.\d\d$/.test(text)) return formatMoney(text);
    if (!/^\d{4}-\d\d-\d\d$/.test(text)) return text;
    return asked === "birth_date" ? t("forms.age", { date: words.day(text), age: view.year - Number(text.slice(0, 4)), year: view.year }) : words.day(text);
  };
  const answer = (key: string) => inWords(split(key)[1] ?? key, view.answers[key]);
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
      const paper = documents.find((doc) => doc.id === ref.document_id);
      const held = paper?.boxes[ref.box ?? ""];
      // The amounts of a bank abroad are in the currency of the account.
      const abroad = paper && isAbroad(paper.kind) && isMoney(held) ? `${printMoney(held)} ${String(paper.boxes.currency ?? "")}`.trim() : undefined;
      return { key, ref, name: words.paperBox(ref), value: abroad ?? plain(held === false ? undefined : held), to: words.paperPath(ref.document_id) };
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

  /** What an empty place for a personal detail is called, and whose detail it is. */
  const detail = (what: string): string => {
    const [who, part = who] = split(what);
    const own = keyOr(`forms.detail.${who === "couple" ? who : part}`, "line.other");
    if (own === "line.other") return detailWhose(t, view.names, what);
    return ["couple", "bank", "taxpayer"].includes(who) ? t(own) : t("answer.pair", { name: who === "spouse" ? t("export.group.spouse") : personName(who), value: t(own) });
  };

  /** Its place on the forms of 2025, whose numbers the notes and sentences on a line go by. */
  const home = (sheet: string, line: string) => homeOf(view.sheets.find(({ key }) => key === sheet)?.form ?? sheet, line, view.year);
  /** What a line is, or why it stands there, for those that matter most or surprise. */
  const about = (sheet: string, { line, value, source: { op, inputs } }: Cell): string | undefined => {
    const [form, number = ""] = split(home(sheet, line));
    const side = form === "f1040x" ? (/\.(original|net_change)$/.exec(line)?.[1] ?? (isNew(form, line) ? "new" : line)) : number;
    const main = /^f1040(nr)?$/.test(form) ? number : "";
    if (view.goal === "amend" && sheetAt(sheet)?.role === "return" && /^(34|35a|37)$/.test(main))
      return words.sentences([t("about.corrected"), ...(view.outcome ? [t(`about.corrected.${view.outcome.kind}`, { amount: formatMoney(view.outcome.amount) })] : [])]);
    if (op === "wages_less_treaty_exemption") {
      const exempt = inputs.map((ref) => cellAt(view, ref)).find((cell) => cell)?.value;
      const limit = view.statements.find(({ code }) => code === "treaty_wages")?.params.limit;
      return words.sentences([t("about.less_treaty", { exempt: formatMoney(String(exempt)) }), ...(limit ? [t("about.treaty_limit", { limit: formatMoney(String(limit)) })] : [])]);
    }
    if (op === "period_share") return undefined; // less than the sentence on the line says
    const find = (key: string) => keyOr(`about.${key}`, "line.other");
    // The letters of the adjustments to one sale stand together in one place.
    if (form === "f8949" && /\.row\d+\.f$/.test(number))
      return words.sentences([...String(value).toLowerCase()].map((letter) => keyOr(`about.f8949.code.${letter}`, "line.other")).filter((key) => key !== "line.other").map((key) => t(key)));
    const row = /^dependent_\d+(\..+)$/.exec(line)?.[1];
    // Of the two boxes in row 5 of a dependent, one can be left empty. Form 1040-NR prints only the first.
    const alone = row === ".lived_with_you" && /^f1040x?$/.test(form) && !cellAt(view, { form: sheet, line: `${line}_in_us` });
    // A stay that began before the year is written from its first day on.
    const january = /^g\.visit_\d+\.entered$/.test(line) && String(value).startsWith("01/01/");
    const key =
      op === "projected_from_paystub" ? find(`paystub.${main}`)
      : row ? find(`dependent${row}${alone ? ".alone" : ""}`)
      : january ? "about.sched_oi.g.january"
      : op === "state_tax_on_taxed_wages" ? "about.state_tax_share"
      : keyOr(`about.${form}.${side}.${view.year}`, keyOr(`about.${form}.${side}`, find(`main.${main}`)));
    if (key === "line.other") return undefined;
    // The highest amount for each child, out of the sum for all of them.
    const count = Number(cellAt(view, inputs[0] ?? {})?.value);
    return t(key, { year: view.year, ...(form === "sched_8812" && number === "16b" && count > 0 && { each: formatMoney(String(Number(value) / count)) }) });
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

  return { ...words, words, view, mainForm: view.sheets.find(({ role }) => role === "return")?.form ?? "f1040", goal, path, title, whose, pageNo, at: spot, called: name, detail, home, show, plain, fact, ask, about, check, unchecked };
}
export type Facts = ReturnType<typeof makeFacts>;

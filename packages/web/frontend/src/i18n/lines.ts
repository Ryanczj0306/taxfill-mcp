import { keyOr, type MessageKey, type Params } from "./index";

/** The words for one line of a return: `name`, and for a cell of a table its `column`. `{n}` is the row. */
export type LineName = { name: MessageKey; column?: MessageKey; params: Params };

// More than one page of these can be in a return: f8949_2, f8863_3.
const COPIES = /^(f8949|f8863)_\d+$/;
// A line of these can be a row with columns: Schedule D "1a.d", Schedule NEC "2c.c" and "3a", Form 8949 "long_term.2.h".
const TABLES = new Set(["f8949", "sched_d", "sched_nec"]);

// The main form as the comparison names it.
const MAIN: Record<string, string> = { "1040": "f1040", "1040-NR": "f1040nr" };

/** A form's name in the keys `form.<key>`, `form.short.<key>` and `line.<key>.<line>`. */
export const formKey = (form: string) => MAIN[form] ?? form.replace(COPIES, "$1");

/** The keys of a line, or undefined when it has no name; the page then writes `line.unnamed`. */
export function lineName(form: string, line: string): LineName | undefined {
  const own = formKey(form);
  const find = (name: string) => {
    // What the main forms share has one name for all of them.
    const key = keyOr(`line.${own}.${name}`, keyOr(`line.any.${name}`, "line.other"));
    return key === "line.other" ? undefined : key;
  };
  const whole = find(line);
  if (whole) return { name: whole, params: {} };

  // One of a pair of boxes is named by what is asked and the answer it stands for: "c.no", "care_provider_2.household_employee.yes"
  const answer = /^(.+)\.(yes|no)$/.exec(line);
  const asked = answer && lineName(form, `${answer[1]}.ask`);
  if (asked) return { ...asked, column: answer[2] === "yes" ? "yes" : "no" };

  // "h.2025"
  const year = /^(.+)\.(20\d\d)$/.exec(line);
  const days = year && find(`${year[1]}.year`);
  if (days) return { name: days, params: { n: Number(year[2]) } };

  // "treaty_1.country" by its own name, "interest_3.amount" by that of the entry, "22a.ein.4"
  const listed = /^([a-z_.]+)_(\d+)\.([\w.]+)$/.exec(line) ?? /^(22[ab]\.ein)\.(\d)()$/.exec(line);
  const entry = listed && (find(`${listed[1]}.${listed[3]}`) ?? find(listed[1]!));
  if (entry) return { name: entry, params: { n: Number(listed[2]) } };

  // "12.net_change": the columns A and B of Form 1040-X
  const [, of, side] = /^(\d+[ab]?)\.(original|net_change)$/.exec(line) ?? [];
  const row = own === "f1040x" && of !== undefined && find(of);
  if (row) return { name: row, column: side === "original" ? "column.f1040x.original" : "column.f1040x.net_change", params: {} };

  if (!TABLES.has(own)) return undefined;
  const cell = /^(.+?)(?:\.row(\d+))?\.?([a-h])$/.exec(line);
  const name = cell && find(cell[1]!);
  if (!name) return undefined;
  const column = [`column.${own}.${cell[1]}.${cell[3]}`, `column.${own}.${cell[3]}`, `column.${cell[3]}`]
    .map((key) => keyOr(key, "line.other"))
    .find((key) => key !== "line.other");
  return { name, column, params: cell[2] ? { n: Number(cell[2]) } : {} };
}

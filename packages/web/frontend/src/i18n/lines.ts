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
    const key = keyOr(`line.${own}.${name}`, "line.other");
    return key === "line.other" ? undefined : key;
  };
  const whole = find(line);
  if (whole) return { name: whole, params: {} };

  // "interest_3.amount", "treaty_1.exempt_amount", "care_provider_2.amount_paid"
  const listed = /^([a-z_]+)_(\d+)\.\w+$/.exec(line);
  const entry = listed && find(listed[1]!);
  if (entry) return { name: entry, params: { n: Number(listed[2]) } };

  if (!TABLES.has(own)) return undefined;
  const cell = /^(.+?)(?:\.row(\d+))?\.?([a-h])$/.exec(line);
  const name = cell && find(cell[1]!);
  if (!name) return undefined;
  const column = [`column.${own}.${cell[1]}.${cell[3]}`, `column.${own}.${cell[3]}`, `column.${cell[3]}`]
    .map((key) => keyOr(key, "line.other"))
    .find((key) => key !== "line.other");
  return { name, column, params: cell[2] ? { n: Number(cell[2]) } : {} };
}

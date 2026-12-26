import type { T } from "@/lib/text";
import { keyOr, type MessageKey, type Params } from "./index";

/** The words for one line of a return: `name`, and for a cell of a table its `column`. `{n}` is the row. */
export type LineName = { name: MessageKey; column?: MessageKey; params: Params };

// More than one page of these can be in a return: f8949_2, f8863_3, f8843_2.
const COPIES = /^(f8949|f8863|f8843)_\d+$/;
// A line of these can be a row with columns: Schedule D "1a.d", Schedule NEC "2c.c" and "3a", Form 8949 "long_term.2.h".
const TABLES = new Set(["f8949", "sched_d", "sched_nec"]);

// The lines whose number has another meaning on the forms from 2026 on than on those of 2025, and where their name stands: at the
// number that the line had in 2025, at a word, or at another form's line. compute/lines.py has the lines the calculator moves.
const SINCE_2026: Record<string, Record<string, string>> = {
  f1040: {
    "13a": "13b", "13b": "13a", "24a": "24", "32a": "32",
  },
  f1040nr: {
    "citizen_or_work_authorized.ask": "citizen_or_work_authorized.you.ask", "12a": "12", "12b": "f1040.12f", "13a": "13c", "13b": "13a", "13c": "13b", "24a": "24", "24b": "f1040.24b",
    "24c": "f1040.24c", "32a": "32", "32b": "f1040.32b", "32c": "f1040.32c",
  },
  sched_1: {
    14: "moving_costs",
  },
  sched_1a: {
    5: "4c", 7: "5", 8: "6", 9: "7", 10: "8", 11: "9", 12: "10", 13: "11", 14: "12", 15: "13", 17: "14a", 19: "14b", 20: "14c",
    21: "15", 22: "16", 23: "17", 24: "18", 25: "19", 26: "20", 27: "21", "28a.i": "22a.i", "28a.ii": "22a.ii", "28a.iii": "22a.iii",
    "28b.ii": "22b.ii", "28b.iii": "22b.iii", 29: "23", 30: "24", 31: "25", 32: "26", 33: "27", 34: "28", 35: "29", 36: "30",
    37: "31", 38: "32", 39: "33", 40: "34", 41: "35", "42a": "36a", "42b": "36b", 43: "37", 44: "38",
  },
  sched_2: {
    5: "8", 6: "12", 7: "14", 8: "15", 9: "16", 10: "19", 11: "medicare_on_business", 12: "20", "13a": "17a", "13b": "17b",
    "13c": "17c", "13d": "17d", "13e": "17e", "13f": "17f", "13g": "17g", "13h": "17h", "13i": "17i", "13j": "17j", "13k": "17k",
    "13l": "17l", "13m": "17m", "13n": "17n", "13o": "17o", "13z": "17z", 14: "other_income_taxes", 15: "income_taxes",
    "16a": "5", "16b": "6", "16c": "7", "17a": "9", "17b": "medicare_on_wages", "17c": "13", "17d": "taxes_on_pay",
    18: "excess_contributions", "19a": "17p", "19b": "17q", 20: "employment_taxes",
  },
  sched_3: {
    "5b": "sched_1.22",
  },
  sched_a: {
    "8d": "mortgage_insurance", "8e": "mortgage", 13: "sched_1.22", 14: "13", 15: "gifts_after_floor", 16: "disaster", 18: "17",
  },
  sched_a_nr: {
    4: "sched_a.gifts_after_floor", 5: "4", 6: "5", 7: "sched_a.disaster", "8a": "sched_a.17a", "8b": "sched_a.17b", "8c": "sched_a.17c",
    "8d": "sched_a.17d", "8e": "sched_a.17e", "8f": "sched_a.17f", "8g": "sched_a.17g", "8h": "sched_a.17h", "8i": "sched_a.17i",
    "8j": "sched_a.17j", "8k": "sched_a.17k", "8z": "sched_a.17z", 9: "8",
  },
  f8959: {
    8: "14", 9: "15", 10: "16", 11: "17", 12: "pay_and_railroad", 13: "8", 14: "9", 15: "10", 16: "11", 17: "12", 18: "13",
  },
  f8995: {
    15: "before_minimum", 16: "minimum", 17: "15", 18: "16", 19: "17",
  },
};
// Schedule 1-A from 2026 on lists employers and businesses in rows a to e: "4b.iii" is the second row.
const ROWS = /^(4|6|16|18)([a-e])\.([ivx]+)$/;

// The main form as the comparison names it.
const MAIN: Record<string, string> = { "1040": "f1040", "1040-NR": "f1040nr" };

/** A form's name in the keys `form.<key>`, `form.short.<key>` and `line.<key>.<line>`. */
export const formKey = (form: string) => MAIN[form] ?? form.replace(COPIES, "$1");

/** Where the words of a line stand: "f1040nr.12" for line 12a of Form 1040-NR for 2026, which is line 12 on the form for 2025. */
export function homeOf(form: string, line: string, year: number): string {
  const own = formKey(form);
  const moved = year >= 2026 ? SINCE_2026[own] : undefined;
  const number = moved && Object.hasOwn(moved, line) ? moved[line]! : line;
  return /^(f\d|sched_)/.test(number) ? number : `${own}.${number}`;
}

/** One thing to fill in with the pen: a question for its boxes "yes" and "no", a number for the boxes of its digits. */
export const penLine = (line: string) => line.replace(/\.(yes|no)$/, ".ask").replace(/^(22[ab]\.ein)\.\d$/, "$1.all");
/** What such a place is called: "The school sent Form 1098-T for this year: tick Yes or No". */
export function penName(t: T, form: string, line: string, year: number): string | undefined {
  const at = penLine(line);
  const found = at === line ? undefined : lineName(form, at, year);
  if (!found) return undefined;
  const name = t(found.name, found.params);
  return at.endsWith(".ask") ? t("line.tick_one", { name }) : name;
}

/** The keys of a line, or undefined when it has no name; the page then writes `line.unnamed`. */
export function lineName(form: string, line: string, year: number): LineName | undefined {
  const own = formKey(form);
  const find = (number: string) => {
    const home = homeOf(own, number, year);
    // What the main forms share has one name for all of them.
    const key = keyOr(`line.${home}`, home.startsWith(`${own}.`) ? keyOr(home.replace(own, "line.any"), "line.other") : "line.other");
    return key === "line.other" ? undefined : key;
  };
  const whole = find(line);
  if (whole) return { name: whole, params: {} };

  // One of a pair of boxes is named by what is asked and the answer it stands for: "c.no", "care_provider_2.household_employee.yes"
  const answer = /^(.+)\.(yes|no)$/.exec(line);
  const asked = answer && lineName(form, `${answer[1]}.ask`, year);
  if (asked) return { ...asked, column: answer[2] === "yes" ? "yes" : "no" };

  // "h.2025"
  const counted = /^(.+)\.(20\d\d)$/.exec(line);
  const days = counted && find(`${counted[1]}.year`);
  if (days) return { name: days, params: { n: Number(counted[2]) } };

  const [, part, letter, cellOf] = (own === "sched_1a" && year >= 2026 && ROWS.exec(line)) || [];
  const listing = part && find(`${part}.${cellOf}`);
  if (listing) return { name: listing, params: { n: letter!.charCodeAt(0) - 96 } };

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

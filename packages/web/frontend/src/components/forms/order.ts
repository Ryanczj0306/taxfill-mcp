import type { Ref } from "@/components/checkup/types";
import { isItem, isLeft, STATEMENT_LINE, type Blank, type Cell, type CheckState, type FormsView, type Item, type Place, type Statement } from "@/lib/forms";

/** All words and ticks of one sheet: `/forms/<sheet>.words`. They are confirmed together, once all of them are on the screen. */
export const WORDS = "words";
/** Part II of Form 1040-X is a text to read on its own, and to rewrite. */
export const PART_II = { sheet: "f1040x", line: "explanation" };

/** One stop on the way through the forms: an amount, the words of a sheet, or a page of our own. */
export type Stop = {
  /** In the address, "f1040.25a". */
  at: string;
  sheet: string;
  state: CheckState;
  cells: Cell[];
  /** Every page of ours with this code. */
  pages: Statement[];
};

export const addressOf = (sheet: string, line: string) => `${sheet}.${line}`;
/** A sheet's key has no dot, a line can have several. */
export const split = (at: string): [sheet: string, line: string | undefined] => {
  const dot = at.indexOf(".");
  return dot < 0 ? [at, undefined] : [at.slice(0, dot), at.slice(dot + 1)];
};

/** The state that asks for the most, for what is confirmed together. */
const RANK: CheckState[] = ["failed", "changed", "open", "waits", "checked", "follows"];
const together = (states: CheckState[]) => RANK.find((state) => states.includes(state)) ?? "follows";

/** Places on one printed line differ by a hair. */
const SAME_LINE = 0.006;
export const onPaper = (a: Place, b: Place) => {
  const [p, q] = [a.rects[0], b.rects[0]];
  if (a.page !== b.page || !p || !q) return (a.page ?? 99) - (b.page ?? 99) || Number(!p) - Number(!q);
  return Math.abs(p.top - q.top) > SAME_LINE ? p.top - q.top : p.left - q.left;
};

const alone = (sheet: string, { kind, line }: Cell) =>
  kind === "amount" || kind === "count" || (sheet === PART_II.sheet && line === PART_II.line);

/** Everything there is to stop at, as the paper has it: of each sheet the amounts, then its words; our own pages last. */
export function stopsOf(view: FormsView): Stop[] {
  const sheets = view.sheets.flatMap(({ key }) => {
    const cells = [...(view.cells[key] ?? [])].sort(onPaper);
    const words = cells.filter((cell) => !alone(key, cell));
    return [
      ...cells.filter((cell) => alone(key, cell)).map((cell): Stop => ({ at: addressOf(key, cell.line), sheet: key, state: cell.state, cells: [cell], pages: [] })),
      ...(words.length > 0 ? [{ at: addressOf(key, WORDS), sheet: key, state: together(words.map(({ state }) => state)), cells: words, pages: [] }] : []),
    ];
  });
  const pages = [...new Set(view.statements.map(({ code }) => code))].map((code): Stop => {
    const own = view.statements.filter((page) => page.code === code);
    return { at: addressOf(code, STATEMENT_LINE), sheet: code, state: together(own.map(({ state }) => state)), cells: [], pages: own };
  });
  return [...sheets, ...pages];
}

/** What a click on "Matches" confirms. What failed cannot be. */
export const leftAt = ({ sheet, cells, pages }: Stop): Item[] =>
  pages.length > 0
    ? pages.some(isLeft) ? [{ sheet, line: STATEMENT_LINE }] : []
    : cells.filter(isLeft).map(({ line }) => ({ sheet, line }));
/** What can be marked as not looked at again. */
export const checkedAt = ({ sheet, cells, pages }: Stop): Item[] =>
  pages.length > 0
    ? pages.some(({ state }) => state === "checked") ? [{ sheet, line: STATEMENT_LINE }] : []
    : cells.filter(({ state }) => state === "checked").map(({ line }) => ({ sheet, line }));
export const itemsAt = ({ cells, pages }: Stop): number => (pages.length > 0 ? 1 : cells.filter(isItem).length);

/** The next stop with something left, from here on and then from the start. */
export function nextLeft(stops: Stop[], at?: string): Stop | undefined {
  const here = stops.findIndex((stop) => stop.at === at);
  return [...stops.slice(here + 1), ...stops.slice(0, Math.max(here, 0))].find((stop) => leftAt(stop).length > 0);
}

export type Target =
  | { kind: "stop"; stop: Stop; cell?: Cell }
  | { kind: "sheet"; sheet: string }
  | { kind: "blank"; sheet: string; blank: Blank };
/** What an address means. Undefined: that place is not on the forms (any more). */
export function find(view: FormsView, stops: Stop[], at: string): Target | undefined {
  const [sheet, line] = split(at);
  const known = view.sheets.some(({ key }) => key === sheet);
  if (line === undefined) return known ? { kind: "sheet", sheet } : undefined;
  const exact = stops.find((stop) => stop.at === at);
  if (exact) return { kind: "stop", stop: exact, cell: exact.cells.length === 1 && at !== addressOf(sheet, WORDS) ? exact.cells[0] : undefined };
  // A word or a tick has no stop of its own.
  const cell = view.cells[sheet]?.find((one) => one.line === line);
  const words = cell && stops.find((stop) => stop.at === addressOf(sheet, WORDS));
  if (words) return { kind: "stop", stop: words, cell };
  const blank = view.blanks[sheet]?.find((one) => one.line === line);
  return blank && { kind: "blank", sheet, blank };
}

export const cellAt = (view: FormsView, { form = "", line = "" }: Ref): Cell | undefined => view.cells[form]?.find((cell) => cell.line === line);

/** Walks back from a cell over the lines it was worked out from. */
function walk(view: FormsView, from: Cell, visit: (cell: Cell, ref: Ref) => void, leaf: (ref: Ref, filed: boolean) => void) {
  const seen = new Set<string>();
  const go = (cell: Cell) => {
    for (const ref of cell.source.inputs) {
      const key = JSON.stringify(ref);
      if (seen.has(key)) continue;
      seen.add(key);
      const before = ref.line !== undefined && cell.source.kind !== "filed" ? cellAt(view, ref) : undefined;
      if (!before) leaf(ref, cell.source.kind === "filed");
      else {
        visit(before, ref);
        go(before);
      }
    }
  };
  go(from);
}
/** The items that a sum waits for, the nearest first. */
export function waitsFor(view: FormsView, cell: Cell): Ref[] {
  const found: Ref[] = [];
  walk(view, cell, (before, ref) => isItem(before) && before.state !== "checked" && found.push(ref), () => undefined);
  return found;
}
/** The boxes of documents, the answers and the lines of the return that was sent, on which a cell rests, however far back. */
export function leavesOf(view: FormsView, cell: Cell): { ref: Ref; filed: boolean }[] {
  const found: { ref: Ref; filed: boolean }[] = [];
  walk(view, cell, () => undefined, (ref, filed) => (filed || ref.line === undefined) && found.push({ ref, filed }));
  return found;
}

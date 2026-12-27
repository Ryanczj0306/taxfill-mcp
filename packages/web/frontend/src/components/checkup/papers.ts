import type { Owner } from "@/lib/api";

/** What tells the sales of one broker apart. Days are ISO; null: not on the paper, or several. */
export type Sale = { what: string | null; came: string | null; gone: string | null; price: string | null };
/** A paper as a sentence names it. `until`: the last day of a deposit abroad, `country`: that of an account abroad. A document of the list has its boxes, the other pages get `sale`. */
export type Paper = { id: string; kind: string; payer: string; owner: Owner; sale?: Sale; until?: string | null; country?: string | null; boxes?: Record<string, string | boolean> };
type Part = [keyof Sale, string];

const day = (typed: unknown): string | null => {
  const text = String(typed ?? "").trim();
  const [, month, date, year] = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text) ?? [];
  if (year) return `${year}-${month!.padStart(2, "0")}-${date!.padStart(2, "0")}`;
  return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : null;
};
function saleOf({ kind, sale, boxes }: Paper): Sale | undefined {
  if (sale || kind !== "1099-B" || !boxes) return sale;
  const price = String(boxes["1d"] ?? "").replaceAll(",", "");
  return {
    what: String(boxes["1a"] ?? "").trim().replace(/\s+/g, " ") || null, came: day(boxes["1b"]), gone: day(boxes["1c"]),
    price: /^-?\d+(\.\d+)?$/.test(price) ? price : null,
  };
}

/** One broker sends a Form 1099-B for many sales. Where another has the same name, this says as much as tells them apart. */
export function whichSale(paper: Paper, all: Paper[]): Part[] {
  const mine = saleOf(paper);
  const others = all.filter((d) => d.id !== paper.id && d.kind === paper.kind && d.payer === paper.payer).map(saleOf);
  if (!mine || others.length === 0) return [];
  const said = (names: (keyof Sale)[]) => names.flatMap((name): Part[] => (mine[name] ? [[name, mine[name]]] : []));
  const levels: (keyof Sale)[][] = [["what", "gone"], ["what", "gone", "price"], ["what", "came", "gone", "price"]];
  const alone = levels.find((names) => !others.some((other) => names.every((name) => (other?.[name] ?? null) === mine[name])));
  return said(alone ?? levels[2]!);
}

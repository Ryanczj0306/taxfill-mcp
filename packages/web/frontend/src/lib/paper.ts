import type { BoxSpec, DocumentKind, DocumentList } from "@/lib/api";

/** Boxes that hold the payer's own name. The page asks for the payer once and fills this box with it. */
const PAYER_BOXES = new Set([
  "employer_name", "payer_name", "filer_name", "lender_name", "trustee_name", "corporation_name", "transferor_name",
  "partnership_name",
]);
export const payerBox = (boxes: BoxSpec[]): string | undefined => boxes.find((box) => PAYER_BOXES.has(box.key))?.key;

/** "Box 1 — Wages, tips" as its place on the paper and its printed name. A pay stub's boxes have only names. */
export function splitLabel(label: string): { place?: string; name: string } {
  const match = /^((?:Box|Line|Part|Header|Check to indicate)\b(?:[^(—]|\([^)]*\))*) — (.+)$/.exec(label);
  return match ? { place: match[1]!, name: match[2]! } : { name: label };
}

/** "Box 13" gives "13"; "Box 14a (before 2026: box 14)" gives "14a"; anything longer stays as printed. */
export function boxNumber(place: string | undefined): string | undefined {
  return place && /^Box (\w+)(?: \(.*\))?$/.exec(place)?.[1];
}

/** Boxes that no figure needs. Nobody is asked to copy them: the country of a Form 1042-S is known from the interview. */
const NOT_ASKED: Record<string, string[]> = { "1042-S": ["13b"] };

/** What a label says of the years, in the engine's wordings (printed_number in taxfill_core/extract.py):
 *  "Box 12 (before 2022: box 11)", "Box 7 (before 2025: no number)", "Box 1b (2026 onward)", "Box 16 (through 2020)", and
 *  for the lettered items of a Schedule K-1 "Part II item H (2021 onward; 2020: item G)". Words that are no rule stay:
 *  "Part II line 17 (ZIP Code; 2020 onward)". */
const PLACE = /^(Box|Part \w+ (?:item|line)|Part) (\w+) \(([^)]+)\) — /;
const RULE = /^(?:(?:before (\d{4})|(\d{4})(?:-(\d{4}))?): (?:(?:box|item) (\w+)|no number)|(\d{4}) onward|through (\d{4}))$/;

/** The label as one year's paper prints it, and whether that paper has the box at all. `number`: the box had this one then. */
function labelFor(label: string, year: number): { label: string; there: boolean; number?: number } {
  const [words, place, now, said] = PLACE.exec(label) ?? [];
  const parts = (said ?? "").split("; ");
  const rules = parts.map((part) => RULE.exec(part)).filter((rule) => rule !== null);
  if (!words || rules.length === 0) return { label, there: true };
  const kept = parts.filter((part) => !RULE.test(part)).join("; ");
  const rest = `${kept && ` (${kept})`} — ${label.slice(words.length)}`;
  const then = rules.find(([, before, from, to]) =>
    before ? year < Number(before) : from ? year >= Number(from) && year <= Number(to ?? from) : false,
  );
  if (then?.[4]) return { label: `${place} ${then[4]}${rest}`, there: true, number: Number.parseInt(then[4], 10) };
  if (then) return { label: label.slice(words.length), there: true };
  const there = !rules.some((rule) => year < Number(rule[5] ?? 0) || year > Number(rule[6] ?? 9999));
  return { label: `${place} ${now}${rest}`, there };
}

/** The boxes as one year's paper prints them: each with that year's number, and without the boxes that paper does not
 *  have. A box that is already `used` stays, so that saving keeps it. */
export function kindForYear(kind: DocumentKind, year: number, used: ReadonlySet<string>): DocumentKind {
  const moved = new Map<string, number>();
  const boxes = kind.boxes.flatMap((box) => {
    const { label, there, number } = labelFor(box.label, year);
    if (!used.has(box.key) && (!there || NOT_ASKED[kind.kind]?.includes(box.key))) return [];
    if (number) moved.set(box.key, number);
    // A day has a field of its own, which shows how to write it.
    return [{ ...box, label: isDayBox(kind.kind, box.key) ? label.replace(" (YYYY-MM-DD)", "") : label }];
  });
  // Boxes 6 and 8 of Form 1099-K were swapped before 2026: they stand in the order of that year's paper.
  const inOrder = boxes.filter((box) => moved.has(box.key)).sort((a, b) => moved.get(a.key)! - moved.get(b.key)!);
  return { ...kind, boxes: boxes.map((box) => (moved.has(box.key) ? inOrder.shift()! : box)) };
}

/** Rows of box keys in the order of the paper form. Kinds not listed go two boxes to a row in the engine's order. */
const LAYOUTS: Record<string, string[][]> = {
  "W-2": [
    ["employee_name"],
    ["1", "2"],
    ["3", "4"],
    ["5", "6"],
    ["7", "8"],
    ["10", "11"],
    ["12a", "12b"],
    ["12c", "12d"],
    ["13_statutory", "13_retirement", "13_sick_pay"],
    ["14a", "14b"],
    ["15_state", "16", "17"],
    ["18", "19", "20"],
  ],
  "Foreign bank interest": [["country", "currency"], ["interest", "tax_withheld"], ["highest_balance", "balance_december_31"]],
  "Foreign bank deposit": [["country", "currency"], ["deposit_amount", "interest_at_end"], ["first_day", "last_day"], ["tax_withheld"]],
  "1042-S": [["1", "2"], ["3a", "3b"], ["4a", "7a"], ["10"]],
  "1099-INT": [["1", "2"], ["3", "4"], ["8"]],
  "1099-DIV": [["1a", "1b"], ["2a", "3"], ["4", "5"], ["7", "12"]],
  "1099-B": [
    ["applicable_8949_checkbox"],
    ["1a"],
    ["1b", "1c"],
    ["1d", "1e"],
    ["1f", "1g"],
    ["2_short_term", "2_long_term", "2_ordinary"],
    ["3_collectibles", "3_qof"],
    ["4", "13"],
    ["5", "7", "12"],
    ["6_gross_proceeds", "6_net_proceeds"],
  ],
};

export function layout(kind: string, boxes: BoxSpec[]): BoxSpec[][] {
  const payer = payerBox(boxes);
  const left = new Map(boxes.filter((box) => box.key !== payer).map((box) => [box.key, box]));
  const rows: BoxSpec[][] = [];
  for (const keys of LAYOUTS[kind] ?? []) {
    const row = keys.flatMap((key) => left.get(key) ?? []);
    for (const box of row) left.delete(box.key);
    if (row.length > 0) rows.push(row);
  }
  // Boxes this page does not know the place of, a new one of the engine's among them, are never dropped.
  let row: BoxSpec[] = [];
  for (const box of left.values()) {
    const last = row.at(-1);
    if (last && (row.length === (last.type === "checkbox" ? 3 : 2) || (last.type === "checkbox") !== (box.type === "checkbox"))) {
      rows.push(row);
      row = [];
    }
    row.push(box);
  }
  if (row.length > 0) rows.push(row);
  return rows;
}

/** What the answers say of the papers. `student`: here to study or as an exchange visitor. `idle`: nobody worked in the US. `noPay`: the
 *  calculator was told that no Form W-2 came or that there was no job. */
export type Expected = { student?: boolean; idle?: boolean; noPay?: boolean };
/** The papers to look for. A W-2 comes first for everyone who may have had a job, and for a student Form 1042-S after it. */
export function checklist({ documents, required }: DocumentList, { student = false, idle = false }: Expected = {}): DocumentList["required"] {
  const first = [...(idle ? [] : ["W-2"]), ...(student ? ["1042-S"] : [])].map((kind) => ({
    kind,
    status: documents.some((d) => d.kind === kind) ? ("have" as const) : ("missing" as const),
  }));
  const abroad = documents.some((d) => isAbroad(d.kind));
  const rows = [
    ...first,
    ...required.map((r) => (abroad && r.kind === "foreign account statement" && r.status === "missing" ? { ...r, status: "have" as const } : r)).filter((r) => !first.some(({ kind }) => kind === r.kind) && r.status !== "not_applicable" && !(idle && r.kind === "W-2" && r.status === "missing")),
  ];
  return [...new Map(rows.map((r) => [r.kind + r.status, r])).values()];
}

/** Text for the engine, a day on the paper. */
export const isDayBox = (kind: string, key: string) => DAYS[kind]?.includes(key) ?? false;
const DAYS: Record<string, string[]> = { paystub: ["pay_date", "period_start", "period_end"], "Foreign bank deposit": ["first_day", "last_day"] };
/** An entry about a bank abroad. Its amounts are in the currency of the account. */
export const INTEREST_ABROAD = "Foreign bank interest";
export const DEPOSIT_ABROAD = "Foreign bank deposit";
export const isAbroad = (kind: string) => kind.startsWith("Foreign bank ");
/** W-2 box 12 is one text for the engine, "D 5000.00", and two spaces on the paper. */
export const isCodeAmount = (kind: string, key: string) => kind === "W-2" && /^12[a-d]$/.test(key);
export function splitCodeAmount(text: string): { code: string; amount: string } {
  const match = /^\s*([A-Za-z]{0,2})[\s:]*(.*)$/.exec(text);
  return { code: match?.[1] ?? "", amount: match?.[2]?.trim() ?? "" };
}

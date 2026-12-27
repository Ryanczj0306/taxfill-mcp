// Calendar days as ISO strings. UTC inside, so no time zone moves a date.
const ISO = /^\d{4}-\d{2}-\d{2}$/;

/** What a date field holds while only a part of the date is typed. The browser calls such a field empty, and empty would
 *  be an answer taken back. It is no day, so whatever asks for one takes it for an unfinished one. */
export const HALF_TYPED = "half";

/** A real day in a year someone could mean. A date input reports year 0002 while "2024" is being typed. */
export function isDay(text: string): boolean {
  if (!ISO.test(text) || text < "1900-01-01" || text > "2100-12-31") return false;
  const time = Date.parse(`${text}T00:00:00Z`);
  return !Number.isNaN(time) && new Date(time).toISOString().startsWith(text);
}

/** Today by this computer's clock and time zone, which are also the server's. */
export function today(): string {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}

/** A day as a pay stub prints it, 12/15/2026, or as it is stored. "" for what is no day. */
export function readDay(text: string): string {
  const [, month = "", day = "", year = ""] = /^(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})$/.exec(text.trim()) ?? [];
  const iso = year ? `${year.padStart(4, "20")}-${month.padStart(2, "0")}-${day.padStart(2, "0")}` : text.trim();
  return isDay(iso) ? iso : "";
}

export function addDays(day: string, count: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + count * 86_400_000).toISOString().slice(0, 10);
}

/** The last day for the employer to send the Form W-2 of a year: January 31, or the next weekday (IRC 7503). */
export function w2Day(year: number): string {
  const last = `${year + 1}-01-31`;
  const weekday = new Date(`${last}T00:00:00Z`).getUTCDay();
  return addDays(last, weekday === 6 ? 2 : weekday === 0 ? 1 : 0);
}

export const daysBetween = (from: string, to: string): number =>
  Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);

/** What money that grew from one day to another earned a year, in percent and compounded once a year. The calculator works
 *  it out by itself (compute/foreign_interest.py) and gets the same. */
export function percentAYear(amount: number, interest: number, first: string, last: string): string | undefined {
  if (!isDay(first) || !isDay(last) || last <= first || amount <= 0 || interest <= 0) return undefined;
  // February 29 is March 1 in other years.
  const after = (years: number) => new Date(Date.UTC(Number(first.slice(0, 4)) + years, Number(first.slice(5, 7)) - 1, Number(first.slice(8)))).toISOString().slice(0, 10);
  let full = 0;
  while (after(full + 1) <= last) full += 1;
  const years = full + daysBetween(after(full), last) / daysBetween(after(full), after(full + 1));
  return ((((amount + interest) / amount) ** (1 / years) - 1) * 100).toFixed(2);
}

export type Span = { start: string; end: string | null };
export type Seam =
  | { kind: "gap"; before: number; after: number; from: string; to: string }
  | { kind: "overlap"; before: number; after: number; from: string; to: string }
  | { kind: "open"; before: number; after: number };

/** Where dated rows leave a hole or cover a day twice. Positions are those of `spans`; rows without dates are skipped. */
export function seams(spans: (Span | undefined)[]): Seam[] {
  const rows = spans.flatMap((span, at) => (span ? [{ ...span, at }] : [])).sort((a, b) => a.start.localeCompare(b.start));
  const found: Seam[] = [];
  for (let i = 1; i < rows.length; i++) {
    const [before, after] = [rows[i - 1]!, rows[i]!];
    const at = { before: before.at, after: after.at };
    if (before.end === null) found.push({ kind: "open", ...at });
    else if (after.start <= before.end)
      found.push({ kind: "overlap", ...at, from: after.start, to: after.end !== null && after.end < before.end ? after.end : before.end });
    else if (daysBetween(before.end, after.start) > 1)
      found.push({ kind: "gap", ...at, from: addDays(before.end, 1), to: addDays(after.start, -1) });
  }
  return found;
}

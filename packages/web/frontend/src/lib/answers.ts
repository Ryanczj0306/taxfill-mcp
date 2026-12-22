import type { Question } from "@/lib/api";
import { isDay } from "@/lib/days";
import { mustSay } from "@/lib/visas";

// What a control holds while someone is typing, and the answer the server takes. Half-typed rows are normal: `toValue`
// returns undefined for them and nothing is sent.
export type VisaRow = { status: string; activity: string; start: string; end: string; ongoing: boolean };
export type TripRow = { left: string; returned: string; away: boolean };
export type PresenceDraft = { left: boolean | null; trips: TripRow[]; counts: Record<string, string> };
export type LivedRow = { state: string; start: string; end: string; ongoing: boolean };
/** `remote` null: not said. It goes back as it came until the box is touched. */
export type WorkedRow = LivedRow & { remote: boolean | null; employer_state: string };
/** `none`: said to have had no home, or done no work, in the US that year. */
export type StatesDraft = { lived: LivedRow[]; worked: WorkedRow[]; no_us_home: boolean; no_us_work: boolean };
export type DependentRow = { name: string; relationship: string; born: string; has_ssn: string; us_status: string };
export type DependentsDraft = { any: boolean | null; rows: DependentRow[] };
export type FormsDraft = Record<string, string>;

export const EMPTY_VISA: VisaRow = { status: "", activity: "", start: "", end: "", ongoing: false };
export const EMPTY_TRIP: TripRow = { left: "", returned: "", away: false };
export const EMPTY_LIVED: LivedRow = { state: "", start: "", end: "", ongoing: false };
export const EMPTY_WORKED: WorkedRow = { ...EMPTY_LIVED, remote: false, employer_state: "" };
export const EMPTY_DEPENDENT: DependentRow = { name: "", relationship: "", born: "", has_ssn: "", us_status: "" };

type Row = Record<string, unknown>;
const text = (value: unknown) => (typeof value === "string" ? value : "");
const list = (value: unknown): Row[] => (Array.isArray(value) ? value : []);
const record = (value: unknown): Row => (typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Row) : {});
const yesNo = (value: unknown) => (value === true ? "yes" : value === false ? "no" : "");

/** The control's contents for a saved answer (or for none). */
export function toDraft(question: Question): unknown {
  const { control, value } = question;
  switch (control) {
    case "yes_no":
      return typeof value === "boolean" ? value : null;
    case "integer":
      return typeof value === "number" ? String(value) : "";
    case "choice":
    case "date":
    case "country":
    case "text":
      return text(value);
    case "visa_periods":
      return list(value).map((row): VisaRow => ({
        status: text(row.status),
        activity: text(row.activity),
        start: text(row.start),
        end: text(row.end),
        ongoing: row.end === null,
      }));
    case "presence": {
      const saved = record(value);
      const trips = list(saved.trips).map((row): TripRow => ({
        left: text(row.left),
        returned: text(row.returned),
        away: row.returned === null,
      }));
      const counts = Object.entries(record(saved.day_counts)).map(([year, days]) => [year, String(days)]);
      return {
        left: trips.length > 0 ? true : saved.no_trips === true ? false : null,
        trips,
        counts: Object.fromEntries(counts),
      } satisfies PresenceDraft;
    }
    case "state_periods": {
      const saved = record(value);
      const span = (row: Row) => ({
        state: text(row.state),
        start: text(row.start),
        end: text(row.end),
        ongoing: row.end === null,
      });
      return {
        lived: list(saved.lived).map(span),
        worked: list(saved.worked).map((row) => ({
          ...span(row),
          remote: typeof row.remote === "boolean" ? row.remote : null,
          employer_state: text(row.employer_state),
        })),
        no_us_home: saved.no_us_home === true,
        no_us_work: saved.no_us_work === true,
      } satisfies StatesDraft;
    }
    case "dependents":
      return {
        any: Array.isArray(value) ? value.length > 0 : null,
        rows: list(value).map((row) => ({
          name: text(row.name),
          relationship: text(row.relationship),
          born: text(row.born),
          has_ssn: yesNo(row.has_ssn),
          us_status: text(row.us_status),
        })),
      } satisfies DependentsDraft;
    case "filed_forms":
      return Object.fromEntries(Object.entries(record(value)).map(([year, form]) => [year, text(form)]));
  }
}

/** The answer to send; null for an answer taken back; undefined while something is still missing or cannot be read. */
export function toValue(question: Question, draft: unknown): unknown {
  switch (question.control) {
    case "yes_no":
      return draft;
    case "choice":
    case "country":
      return draft === "" ? null : draft;
    case "text":
      return text(draft).trim() || null;
    case "date":
      return draft === "" ? null : isDay(text(draft)) ? draft : undefined;
    case "integer": {
      const typed = text(draft).normalize("NFKC").trim();
      return typed === "" ? null : wholeNumber(typed);
    }
    case "visa_periods": {
      const rows = draft as VisaRow[];
      if (rows.length === 0) return null;
      if (!rows.every((row) => visaRowProblem(row) === undefined)) return undefined;
      return rows.map((row) => ({
        status: row.status,
        activity: row.activity || null,
        start: row.start,
        end: row.ongoing ? null : row.end,
      }));
    }
    case "presence": {
      const { left, trips, counts } = draft as PresenceDraft;
      const typed = Object.entries(counts).filter(([, days]) => days.trim() !== "");
      const day_counts = Object.fromEntries(typed.map(([year, days]) => [year, wholeNumber(days)]));
      if (Object.values(day_counts).includes(undefined)) return undefined;
      const rows = left ? trips : [];
      if (left && rows.length === 0) return undefined;
      if (!rows.every((row) => tripProblem(row) === undefined)) return undefined;
      if (left === null && typed.length === 0) return null;
      return {
        trips: rows.map((row) => ({ left: row.left, returned: row.away ? null : row.returned })),
        no_trips: left === false,
        day_counts,
      };
    }
    case "state_periods": {
      const { lived, worked, no_us_home, no_us_work } = draft as StatesDraft;
      if (lived.length + worked.length === 0 && !no_us_home && !no_us_work) return null;
      if (![...lived, ...worked].every((row) => stateRowProblem(row) === undefined)) return undefined;
      const span = ({ state, start, end, ongoing }: LivedRow) => ({ state, start, end: ongoing ? null : end });
      return {
        lived: lived.map(span),
        worked: worked.map((row) => ({
          ...span(row),
          remote: row.remote,
          employer_state: row.employer_state || null,
        })),
        no_us_home,
        no_us_work,
      };
    }
    case "dependents": {
      const { any, rows } = draft as DependentsDraft;
      if (any === null) return null;
      if (!any) return [];
      if (rows.length === 0 || !rows.every((row) => dependentProblem(row) === undefined)) return undefined;
      return rows.map((row) => ({
        name: row.name.trim(),
        relationship: row.relationship || null,
        born: row.born || null,
        has_ssn: row.has_ssn === "" ? null : row.has_ssn === "yes",
        us_status: row.us_status || null,
      }));
    }
    case "filed_forms": {
      const forms = Object.fromEntries(Object.entries(draft as FormsDraft).filter(([, form]) => form !== ""));
      return Object.keys(forms).length === 0 ? null : forms;
    }
  }
}

function wholeNumber(typed: string): number | undefined {
  const plain = typed.normalize("NFKC").trim();
  return /^\d{1,4}$/.test(plain) ? Number(plain) : undefined;
}

export type RowProblem = "status" | "activity" | "start" | "end" | "reversed" | "left" | "returned" | "state" | "name" | "born";

export function visaRowProblem(row: VisaRow): RowProblem | undefined {
  if (row.status === "") return "status";
  if (row.activity === "" && mustSay(row.status)) return "activity";
  if (!isDay(row.start)) return "start";
  if (row.ongoing) return undefined;
  if (!isDay(row.end)) return "end";
  return row.end < row.start ? "reversed" : undefined;
}

export function tripProblem(row: TripRow): RowProblem | undefined {
  if (!isDay(row.left)) return "left";
  if (row.away) return undefined;
  if (!isDay(row.returned)) return "returned";
  return row.returned < row.left ? "reversed" : undefined;
}

export function stateRowProblem(row: LivedRow): RowProblem | undefined {
  if (row.state === "") return "state";
  if (!isDay(row.start)) return "start";
  if (row.ongoing) return undefined;
  if (!isDay(row.end)) return "end";
  return row.end < row.start ? "reversed" : undefined;
}

export function dependentProblem(row: DependentRow): RowProblem | undefined {
  if (row.name.trim() === "") return "name";
  return row.born !== "" && !isDay(row.born) ? "born" : undefined;
}

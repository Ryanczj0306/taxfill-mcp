import type { MessageKey, Params } from "@/i18n";
import { keyOr } from "@/i18n";
import { ApiError, type Note, type Question, type ReturnRow } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/format";
import { stateKey } from "@/lib/places";

export type T = (key: MessageKey, params?: Params) => string;

/** A state in a list to choose from: its letters first in both languages, because that is what people type. */
export const stateOption = (t: T, code: string) => t("states.option", { code, name: t(stateKey(code)).replace(`${code} `, "") }); // the Chinese names have them already

/** "2025 checkup", and a number or the folder's name when a year has more than one of a kind. */
export function returnTitle(t: T, row: Pick<ReturnRow, "kind" | "year" | "return_id">): string {
  const title = t(keyOr(`kind.${row.kind}`, "kind.new"), { year: row.year });
  if (row.return_id === "default") return title;
  // The first checkup is checkup-1. The first new return is "default", so new-1 is the second.
  const n = new RegExp(`^${row.kind}-(\\d{1,6})$`).exec(row.return_id)?.[1];
  const name = n === undefined ? row.return_id : String(Number(n) + (row.kind === "new" ? 1 : 0));
  return name === "1" ? title : t("kind.numbered", { title, name });
}

/** One after the other. A Chinese sentence ends without a space. */
export const sentences = (all: string[]) => all.reduce((said, next) => said + (/[。：？]$/.test(said) ? "" : " ") + next);

/** How far a return has come. `exported`: when the file to sign was made. */
export const stageText = (t: T, locale: string, { stage, exported, outdated }: Pick<ReturnRow, "stage" | "exported" | "outdated">) =>
  stage === "exported" && exported ? t(outdated ? "stage.exported_before" : "stage.exported_on", { date: formatDate(exported, locale) }) : t(keyOr(`stage.${stage}`, "stage.unknown"));

export const ERROR_CODES: Record<string, MessageKey> = {
  not_found: "error.not_found",
  bad_request: "error.invalid",
  invalid_request: "error.invalid",
  method_not_allowed: "error.invalid",
  body_too_large: "error.too_large",
  year_not_supported: "error.unsupported_year",
  kind_not_available: "error.kind",
  workspace_busy: "error.busy",
  storage_unavailable: "error.storage",
  app_moved: "error.moved",
  folder_is_link: "error.linked",
  host_forbidden: "error.forbidden",
  origin_forbidden: "error.forbidden",
  header_required: "error.forbidden",
  changed_elsewhere: "error.changed",
  newer_schema: "error.newer",
  internal: "error.unknown",
  token_invalid: "start.no_session.title",
  answers_damaged: "error.answers_damaged",
};

type Worded = Pick<Question, "id" | "person" | "variant">;
/** The words of a question for its person: `q.<id>.<part>.spouse` where the spouse's differ, else `q.<id>.<part>`.
 *  A variant's own words, `q.<id>.<part>.<variant>`, come first. */
export function questionText(t: T, q: Worded, part: string, year: number): string {
  const key = questionKey(q, part);
  return key ? t(key, { year, next: year + 1 }) : t(part.startsWith("option.") ? "q.other.option" : "q.other.prompt", {
    id: part.startsWith("option.") ? part.slice(7) : q.id,
  });
}
export function questionKey(q: Worded, part: string): MessageKey | undefined {
  const own = `q.${q.id}.${part}`;
  const usual = q.person === "spouse" ? keyOr(`${own}.spouse`, keyOr(own, "q.other.prompt")) : keyOr(own, "q.other.prompt");
  const key = q.variant ? keyOr(`${own}.${q.variant}`, usual) : usual;
  return key === "q.other.prompt" ? undefined : key;
}

const ROWS = new Set(["trip", "period", "other"]);
const MONEY = new Set(["expected", "entered", "base", "max"]);
/** Positions become row numbers, dates and amounts are written the page's way. */
export function readable(params: Record<string, unknown>, locale: string): Params {
  const out: Params = {};
  for (const [name, value] of Object.entries(params)) {
    if (typeof value === "number") out[name] = ROWS.has(name) ? value + 1 : value;
    else if (typeof value !== "string") continue;
    else if (MONEY.has(name)) out[name] = formatMoney(value);
    else if (name === "rate") out[name] = percent(value);
    else out[name] = /^\d{4}-\d{2}-\d{2}$/.test(value) ? formatDate(value, locale) : value;
  }
  return out;
}

/** "0.062" is 6.2%; a form prints "30" for 30%. No rate on these forms is below one percent. */
function percent(rate: string): string {
  const match = /^0?\.(\d+)$/.exec(rate);
  if (!match) return `${rate.replace(/\.0*$/, "")}%`;
  const digits = match[1]!.padEnd(2, "0");
  const rest = digits.slice(2).replace(/0+$/, "");
  return `${Number(digits.slice(0, 2))}${rest && `.${rest}`}%`;
}

/** A code from the engine in words, or a plain sentence that carries the code when this version has none. */
export function noteText(t: T, note: Note, locale: string, area = "code"): string {
  const key = keyOr(`${area}.${note.code}`, "code.other");
  return t(key, key === "code.other" ? { code: note.code } : readable(note.params, locale));
}

/** `code` is set only when this version has no text for it, so the person can still quote it. */
export function errorText(t: T, error: unknown): { text: string; code?: string } {
  if (!(error instanceof ApiError)) return { text: t("error.unknown") };
  const key = Object.hasOwn(ERROR_CODES, error.code) ? ERROR_CODES[error.code] : undefined;
  if (key) return { text: t(key) };
  const problem = keyOr(`code.${error.code}`, "error.unknown");
  if (problem !== "error.unknown") return { text: t(problem, readable(error.params, "en")) };
  // Only something shaped like a code is shown: the server's own words are never put on the page.
  return { text: t("error.unknown"), code: /^[a-z][a-z0-9_.]{0,60}$/.test(error.code) ? error.code : undefined };
}

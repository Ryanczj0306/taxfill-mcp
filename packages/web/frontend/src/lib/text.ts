import type { MessageKey, Params } from "@/i18n";
import { keyOr } from "@/i18n";
import { ApiError, type ReturnRow } from "@/lib/api";

type T = (key: MessageKey, params?: Params) => string;

/** "2025 checkup", and a number or the folder's name when a year has more than one of a kind. */
export function returnTitle(t: T, row: Pick<ReturnRow, "kind" | "year" | "return_id">): string {
  const title = t(keyOr(`kind.${row.kind}`, "kind.new"), { year: row.year });
  if (row.return_id === "default") return title;
  // The first checkup is checkup-1. The first new return is "default", so new-1 is the second.
  const n = new RegExp(`^${row.kind}-(\\d{1,6})$`).exec(row.return_id)?.[1];
  const name = n === undefined ? row.return_id : String(Number(n) + (row.kind === "new" ? 1 : 0));
  return name === "1" ? title : t("kind.numbered", { title, name });
}

export const stageText = (t: T, stage: string) => t(keyOr(`stage.${stage}`, "stage.unknown"));

const CODES: Record<string, MessageKey> = {
  not_found: "error.not_found",
  bad_request: "error.invalid",
  invalid_request: "error.invalid",
  method_not_allowed: "error.invalid",
  body_too_large: "error.too_large",
  year_not_supported: "error.unsupported_year",
  kind_not_available: "error.kind",
  workspace_busy: "error.busy",
  storage_unavailable: "error.storage",
  folder_is_link: "error.linked",
  host_forbidden: "error.forbidden",
  origin_forbidden: "error.forbidden",
  header_required: "error.forbidden",
};

/** `code` is set only when this version has no text for it, so the person can still quote it. */
export function errorText(t: T, error: unknown): { text: string; code?: string } {
  if (!(error instanceof ApiError)) return { text: t("error.unknown") };
  const key = Object.hasOwn(CODES, error.code) ? CODES[error.code] : undefined;
  if (key) return { text: t(key) };
  // Only something shaped like a code is shown: the server's own words are never put on the page.
  return { text: t("error.unknown"), code: /^[a-z][a-z0-9_.]{0,60}$/.test(error.code) ? error.code : undefined };
}

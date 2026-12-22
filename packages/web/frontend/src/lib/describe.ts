import { keyOr } from "@/i18n";
import type { Question } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { countries, stateKey } from "@/lib/places";
import { questionText, type T } from "@/lib/text";

type Row = Record<string, unknown>;
const rows = (value: unknown): Row[] => (Array.isArray(value) ? value : []);
const words = (value: unknown) => (typeof value === "string" ? value : "");

/** A visa status in words. One another program wrote in its own words is shown in those words. */
export function statusName(t: T, status: string): string {
  const key = keyOr(`visa.status.${status}`, "choose");
  return key === "choose" ? status : t(key);
}

/** A saved answer in one line, to compare it with what is typed. */
export function describeAnswer(t: T, question: Question, year: number, locale: string): string {
  const { control, state, value } = question;
  if (state === "unknown") return t("interview.dont_know");
  if (state === "open" || value === null) return t("answer.none");
  const day = (iso: unknown) => formatDate(words(iso), locale);
  const span = (row: Row, from = "start", to = "end") =>
    row[to] === null ? t("answer.since", { from: day(row[from]) }) : t("answer.span", { from: day(row[from]), to: day(row[to]) });
  const all = (parts: string[]) => parts.join(t("answer.separator"));
  switch (control) {
    case "yes_no":
      return t(value ? "yes" : "no");
    case "choice":
      return questionText(t, question, `option.${words(value)}`, year);
    case "date":
      return day(value);
    case "country":
      return countries(locale).find((c) => c.code === value)?.name ?? words(value);
    case "integer":
    case "text":
      return String(value);
    case "visa_periods":
      return all(rows(value).map((row) => t("answer.pair", { name: statusName(t, words(row.status)), value: span(row) })));
    case "presence": {
      const { trips, no_trips, day_counts } = value as { trips?: unknown; no_trips?: boolean; day_counts?: Record<string, number> };
      return all([
        ...(no_trips ? [t("presence.stayed")] : []),
        ...rows(trips).map((row, i) =>
          t("answer.pair", { name: t("presence.trip", { n: i + 1 }), value: span(row, "left", "returned") }),
        ),
        ...Object.entries(day_counts ?? {}).map(([counted, days]) =>
          t("answer.pair", { name: counted, value: t("presence.days", { days }) }),
        ),
      ]);
    }
    case "state_periods": {
      const saved = value as { lived?: unknown; worked?: unknown; no_us_home?: boolean; no_us_work?: boolean };
      const places = (part: "lived" | "worked") =>
        rows(saved[part]).map((row) =>
          t("answer.pair", { name: t(`states.${part}`), value: `${t(stateKey(words(row.state)))} ${span(row)}` }),
        );
      return all([
        ...places("lived"),
        ...places("worked"),
        ...(saved.no_us_home ? [t("states.no_home")] : []),
        ...(saved.no_us_work ? [t("states.no_work")] : []),
      ]);
    }
    case "dependents":
      return rows(value).length === 0 ? t("no") : rows(value).map((row) => words(row.name)).join(t("list.separator"));
    case "filed_forms":
      return all(
        Object.entries(value as Row).map(([filed, form]) =>
          t("answer.pair", { name: filed, value: questionText(t, question, `option.${words(form)}`, year) }),
        ),
      );
  }
}

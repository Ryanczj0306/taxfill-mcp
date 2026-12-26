import { ExternalLink, Plus } from "lucide-react";
import { useId, useRef } from "react";
import { Checkbox, Choices, DateField, Field, Input, More, RowCard } from "@/components/fields";
import { useNewRow, type EditorProps } from "@/components/interview/editor";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { EMPTY_TRIP, tripProblem, type PresenceDraft, type TripRow } from "@/lib/answers";
import type { ApiError, YearCount } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { noteText } from "@/lib/text";

const I94 = "https://i94.cbp.dhs.gov/home";
// Said beside the control they are about, or always true: not repeated in the list of notes.
const SAID_ELSEWHERE = new Set(["exceptions_not_applied", "trips_not_answered", "year_not_over"]);
/** Days that the count here never leaves out. They are named from the start: whoever has such days asks before typing. */
export const EXCEPTIONS = [
  "commuter_canada_mexico",
  "transit_under_24_hours",
  "foreign_vessel_crew",
  "medical_condition",
  "nato_visa",
  "us_territory_days",
  "start_date_up_to_10_days",
] as const;

export function PresenceEditor({
  question,
  draft,
  onChange,
  showProblems,
  refused,
}: EditorProps<PresenceDraft> & { refused?: ApiError }) {
  const { t, locale } = useI18n();
  const area = useRef<HTMLDivElement>(null);
  const focusRow = useNewRow(area, draft.trips.length);
  const ask = useId();
  const setTrip = (at: number, change: Partial<TripRow>, now = false) =>
    onChange({ ...draft, trips: draft.trips.map((row, i) => (i === at ? { ...row, ...change } : row)) }, now);
  const add = (from?: "choice") => {
    // Picking the answer is not leaving it: an arrow key has to be able to go on.
    if (!from) focusRow(draft.trips.length);
    onChange({ ...draft, left: true, trips: [...draft.trips, EMPTY_TRIP] });
  };
  const wrong = (at: number) =>
    refused && (refused.params.trip === at || refused.params.other === at)
      ? noteText(t, { code: refused.code, params: refused.params }, locale)
      : undefined;
  const notes = (question.notes ?? []).filter((note) => !SAID_ELSEWHERE.has(note.code));

  return (
    <div ref={area} className="space-y-5">
      <div>
        <p id={ask} className="mb-2 font-medium">
          {t("presence.ever_left")}
        </p>
        <Choices
          labelledBy={ask}
          value={draft.left === null ? null : draft.left ? "left" : "stayed"}
          onPick={(value) => {
            const left = value === "left";
            if (left && draft.trips.length === 0) add("choice");
            else onChange({ ...draft, left }, true);
          }}
          options={[
            { value: "stayed", text: t("presence.stayed"), hint: t("presence.stayed_hint") },
            { value: "left", text: t("presence.left"), hint: t("presence.left_hint") },
          ]}
        />
      </div>

      {draft.left && (
        <div className="space-y-3">
          <ol className="space-y-3">
            {draft.trips.map((row, at) => {
              const problem = tripProblem(row);
              const shown = problem === "reversed" || showProblems ? problem : undefined;
              const server = shown === undefined ? wrong(at) : undefined;
              return (
                <li key={at} data-row={at}>
                  <RowCard
                    title={t("presence.trip", { n: at + 1 })}
                    onRemove={() => {
                      focusRow(-1);
                      onChange({ ...draft, trips: draft.trips.filter((_, i) => i !== at) }, true);
                    }}
                  >
                    <div className="grid gap-4 sm:grid-cols-2">
                      <DateField
                        label={t("presence.left_on")}
                        value={row.left}
                        onChange={(left) => setTrip(at, { left })}
                        problem={shown === "left" ? t("row.problem.date") : server}
                      />
                      <div>
                        {!row.away && (
                          <DateField
                            label={t("presence.returned_on")}
                            value={row.returned}
                            onChange={(returned) => setTrip(at, { returned })}
                            problem={
                              shown === "returned"
                                ? t("row.problem.date")
                                : shown === "reversed"
                                  ? t("presence.reversed")
                                  : undefined
                            }
                          />
                        )}
                        <Checkbox
                          label={t("presence.still_away")}
                          checked={row.away}
                          onChange={(event) => setTrip(at, { away: event.target.checked }, true)}
                        />
                      </div>
                    </div>
                  </RowCard>
                </li>
              );
            })}
          </ol>
          <Button variant="outline" data-add onClick={() => add()}>
            <Plus aria-hidden="true" />
            {t("presence.add_trip")}
          </Button>
        </div>
      )}

      <p className="text-small">
        {t("presence.i94")}{" "}
        <a
          href={I94}
          target="_blank"
          rel="noreferrer noopener"
          className="inline-block text-accent underline underline-offset-2 hover:text-accent-hover"
        >
          {t("presence.i94_link")}
          <ExternalLink aria-hidden="true" className="ml-1 inline size-3.5" />
          <span className="sr-only"> {t("common.new_tab")}</span>
        </a>
      </p>

      <Counts question={question} draft={draft} onChange={onChange} refused={refused} />

      {notes.length > 0 && (
        <ul className="space-y-1.5 text-small text-muted">
          {notes.map((note, i) => (
            <li key={note.code + i}>{noteText(t, note, locale)}</li>
          ))}
        </ul>
      )}
      <More summary={t("presence.not_counted")}>
        <p>{t("presence.exceptions")}</p>
        <ul className="list-disc space-y-1 pl-5">
          {EXCEPTIONS.map((code) => (
            <li key={code}>{t(`code.exception.${code}`)}</li>
          ))}
        </ul>
      </More>
    </div>
  );
}

/** Days per year as the server counts them, each with a place for the person's own count. */
function Counts({
  question,
  draft,
  onChange,
  refused,
}: Pick<EditorProps<PresenceDraft>, "question" | "draft" | "onChange"> & { refused?: ApiError }) {
  const { t, locale } = useI18n();
  const say = (count: YearCount | undefined) => {
    if (!count || count.days === null) return t("presence.days_unknown");
    return t(count.days === 1 ? "presence.one_day" : "presence.days", { days: count.days });
  };
  const detail = (count: YearCount | undefined) => {
    if (!count || count.days === null) return undefined;
    if (count.source === "before_entry") return t("presence.source.before_entry");
    if (count.source === "stated") return t("presence.source.stated");
    if (count.source === "recorded") return t("presence.source.recorded");
    if (count.through) return t("presence.source.so_far", { date: formatDate(count.through, locale) });
    return t("presence.source.trips");
  };
  return (
    <section className="rounded-xl border border-line">
      <h4 className="border-b border-line px-4 py-3 text-small font-semibold">{t("presence.counts")}</h4>
      <ul className="divide-y divide-line">
        {[...(question.years ?? []), ...(question.optional_years ?? [])].map((year) => {
          const count = question.computed?.[year];
          const typed = draft.counts[year] ?? "";
          const bad = typed.trim() !== "" && !/^\d{1,3}$/.test(typed.normalize("NFKC").trim());
          const server =
            refused?.params.year === year
              ? noteText(t, { code: refused.code, params: refused.params }, locale)
              : undefined;
          return (
            <li key={year} className="grid gap-x-6 gap-y-2 px-4 py-3 sm:grid-cols-[1fr_12rem] sm:items-center">
              <p aria-live="polite">
                <span className="mr-3 font-semibold tabular-nums">{year}</span>
                <span className="tabular-nums">{say(count)}</span>
                {question.optional_years?.includes(year) && (
                  <span className="block text-fine">{t("presence.optional", { year, before: year - 1 })}</span>
                )}
                {detail(count) && <span className="block text-fine text-muted">{detail(count)}</span>}
              </p>
              <Field
                label={<span className="font-normal text-muted">{t("presence.own_count", { year })}</span>}
                problem={bad ? t("presence.bad_count") : server}
              >
                {(ids) => (
                  <Input
                    inputMode="numeric"
                    autoComplete="off"
                    maxLength={4}
                    value={typed}
                    onChange={(event) => onChange({ ...draft, counts: { ...draft.counts, [year]: event.target.value } })}
                    className="min-h-11 tabular-nums"
                    {...ids}
                  />
                )}
              </Field>
            </li>
          );
        })}
      </ul>
      <p className="border-t border-line px-4 py-3 text-fine text-muted">{t("presence.rule")}</p>
    </section>
  );
}

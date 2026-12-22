import { Plus } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { Checkbox, DateField, Field, RowCard, Select, Suggestion } from "@/components/fields";
import { focusDate, useNewRow, type EditorProps } from "@/components/interview/editor";
import { Button } from "@/components/ui/button";
import { keyOr, useI18n, type MessageKey } from "@/i18n";
import { EMPTY_VISA, visaRowProblem, type VisaRow } from "@/lib/answers";
import { addDays, isDay, seams, type Span } from "@/lib/days";
import { statusName } from "@/lib/describe";
import { formatDate } from "@/lib/format";
import { noteText } from "@/lib/text";
import { ACTIVITIES, PATHS, type PathId } from "@/lib/visas";

const PATH_IDS = Object.keys(PATHS) as PathId[];
/** Which paper has the first day, for each kind of period. */
function startHint({ status, activity }: VisaRow): MessageKey | undefined {
  if (status === "") return undefined;
  if (status === "H-1B") return "visa.h1b_start";
  return ["opt", "stem_opt", "cap_gap"].includes(activity) ? `visa.start.${activity === "cap_gap" ? "i20" : "ead"}` : "visa.start.entry";
}
/** F-1 time followed by an H-1B from October 1: the wait between them can be covered by the F-1. */
const maybeCapGap = (before: VisaRow, after: VisaRow) =>
  before.status === "F-1" && after.status === "H-1B" && after.start.endsWith("-10-01");

export function VisaEditor({ question, draft, onChange, showProblems, year }: EditorProps<VisaRow[]>) {
  const { t, locale } = useI18n();
  const area = useRef<HTMLDivElement>(null);
  const focusRow = useNewRow(area, draft.length);
  const day = (iso: string) => formatDate(iso, locale);

  const set = (at: number, change: Partial<VisaRow>, now = false) =>
    onChange(draft.map((row, i) => (i === at ? { ...row, ...change } : row)), now);
  const add = (row: VisaRow = EMPTY_VISA) => {
    focusRow(draft.length);
    onChange([...draft, row]);
  };

  if (draft.length === 0)
    return (
      <div ref={area}>
        <p className="mb-2 text-small text-muted">{t("visa.start")}</p>
        <ul className="grid gap-2 sm:grid-cols-2">
          {PATH_IDS.map((id) => (
            <li key={id}>
              <Button
                variant="outline"
                className="h-full w-full justify-start text-left"
                onClick={() => {
                  focusRow(0);
                  onChange(PATHS[id]());
                }}
              >
                {t(`visa.path.${id}`)}
              </Button>
            </li>
          ))}
        </ul>
        <Button variant="ghost" className="mt-2" onClick={() => add()}>
          <Plus aria-hidden="true" />
          {t("visa.path.blank")}
        </Button>
        <p className="mt-2 text-fine text-muted">{t("visa.path.green_card")}</p>
      </div>
    );

  const spans = draft.map((row): Span | undefined =>
    visaRowProblem(row) === undefined ? { start: row.start, end: row.ongoing ? null : row.end } : undefined,
  );
  const found = seams(spans);
  // The server's other notes are the seams below, worked out here while the dates are typed.
  const early = (question.notes ?? []).filter((note) => note.code === "starts_after_first_entry");
  return (
    <div ref={area} className="space-y-4">
      <TimeBar rows={draft} spans={spans} year={year} />
      {early.map((note) => (
        <Seam key={note.code}>
          <p>{noteText(t, note, locale)}</p>
        </Seam>
      ))}
      <ol className="space-y-3">
        {draft.map((row, at) => {
          const problem = visaRowProblem(row);
          const shown = problem === "reversed" || showProblems ? problem : undefined;
          const hint = startHint(row);
          const before = draft[at - 1];
          const follows = before && !before.ongoing && isDay(before.end) ? addDays(before.end, 1) : undefined;
          return (
            <li key={at} data-row={at}>
              <RowCard
                title={t("visa.row", { n: at + 1 })}
                onRemove={() => {
                  focusRow(-1);
                  onChange(draft.filter((_, i) => i !== at), true);
                }}
              >
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label={t("visa.status")} problem={shown === "status" && t("row.problem.status")}>
                    {(ids) => (
                      <Select
                        value={row.status}
                        onChange={(event) => {
                          const status = event.target.value;
                          const only = ACTIVITIES[status]?.length === 1 ? ACTIVITIES[status][0]! : "";
                          set(at, { status, activity: only }, true);
                        }}
                        {...ids}
                      >
                        <option value="">{t("choose")}</option>
                        {[...new Set([...(question.options ?? []), ...(row.status ? [row.status] : [])])].map((status) => (
                          <option key={status} value={status}>
                            {statusName(t, status)}
                          </option>
                        ))}
                      </Select>
                    )}
                  </Field>
                  {(ACTIVITIES[row.status]?.length ?? 0) > 1 && (
                    <Field label={t("visa.activity")} problem={shown === "activity" && t("row.problem.activity")}>
                      {(ids) => (
                        <Select value={row.activity} onChange={(event) => set(at, { activity: event.target.value }, true)} {...ids}>
                          <option value="">{t("choose")}</option>
                          {ACTIVITIES[row.status]!.map((id) => (
                            <option key={id} value={id}>
                              {t(keyOr(`visa.activity.${id}`, "visa.activity.other"))}
                            </option>
                          ))}
                        </Select>
                      )}
                    </Field>
                  )}
                  <div className="sm:col-start-1">
                    <DateField
                      label={t("visa.start_date")}
                      hint={hint && t(hint)}
                      value={row.start}
                      onChange={(start) => set(at, { start })}
                      problem={shown === "start" ? t("row.problem.date") : undefined}
                    />
                    {row.start === "" && follows !== undefined && (
                      <Suggestion
                        onClick={() => {
                          set(at, { start: follows }, true);
                          focusDate(area, at);
                        }}
                      >
                        {t("visa.use_day_after", { date: day(follows) })}
                      </Suggestion>
                    )}
                    {row.start === "" && row.status === "H-1B" && (
                      <Suggestion
                        onClick={() => {
                          set(at, { start: `${year}-10-01` }, true);
                          focusDate(area, at);
                        }}
                      >
                        {t("visa.use_october", { date: day(`${year}-10-01`) })}
                      </Suggestion>
                    )}
                  </div>
                  <div>
                    {!row.ongoing && (
                      <DateField
                        label={t("visa.end_date")}
                        value={row.end}
                        onChange={(end) => set(at, { end })}
                        problem={
                          shown === "end" ? t("row.problem.date") : shown === "reversed" ? t("row.problem.reversed") : undefined
                        }
                      />
                    )}
                    <Checkbox
                      label={t("visa.ongoing")}
                      checked={row.ongoing}
                      onChange={(event) => set(at, { ongoing: event.target.checked }, true)}
                    />
                  </div>
                </div>
              </RowCard>
              {found
                .filter((seam) => Math.max(seam.before, seam.after) === at)
                .map((seam) => (
                  <Seam key={seam.kind + seam.before + seam.after}>
                    <p>
                      {seam.kind === "open"
                        ? t("visa.seam.open", { n: seam.before + 1, next: seam.after + 1 })
                        : t(seam.from === seam.to ? `visa.seam.${seam.kind}_day` : `visa.seam.${seam.kind}`, {
                            n: seam.before + 1,
                            next: seam.after + 1,
                            from: day(seam.from),
                            to: day(seam.to),
                          })}
                    </p>
                    {seam.kind === "gap" && maybeCapGap(draft[seam.before]!, draft[seam.after]!) && (
                      <p className="mt-1">{t("visa.seam.cap_gap")}</p>
                    )}
                    {seam.kind !== "gap" && (
                      <Suggestion
                        onClick={() => {
                          set(seam.before, { ongoing: false, end: addDays(draft[seam.after]!.start, -1) }, true);
                          focusDate(area, seam.before, "last");
                        }}
                      >
                        {t("visa.seam.end_before", { n: seam.before + 1, date: day(addDays(draft[seam.after]!.start, -1)) })}
                      </Suggestion>
                    )}
                  </Seam>
                ))}
            </li>
          );
        })}
      </ol>
      <Button variant="outline" data-add onClick={() => add()}>
        <Plus aria-hidden="true" />
        {t("visa.add")}
      </Button>
    </div>
  );
}

function Seam({ children }: { children: ReactNode }) {
  return (
    <div role="note" className="mt-3 border-l-4 border-accent bg-accent-soft px-4 py-2.5 text-small">
      {children}
    </div>
  );
}

/** The periods to scale, with the tax year marked. The list below says the same in words. */
function TimeBar({ rows, spans, year }: { rows: VisaRow[]; spans: (Span | undefined)[]; year: number }) {
  const { t } = useI18n();
  const dated = spans.flatMap((span, at) => (span ? [{ ...span, at }] : []));
  if (dated.length === 0) return null;
  const from = Math.min(year - 1, ...dated.map((s) => Number(s.start.slice(0, 4))));
  const count = year + 1 - from;
  const share = (iso: string) => {
    const [y = 0, m = 1, d = 1] = iso.split("-").map(Number);
    return Math.max(0, Math.min(100, ((y - from + (m - 1 + (d - 1) / 31) / 12) / count) * 100));
  };
  const step = Math.ceil(count / 8);
  return (
    <div role="img" aria-label={t("visa.bar", { from, to: year })}>
      <div className="relative h-9 overflow-hidden rounded-lg bg-sunken">
        <span className="absolute inset-y-0 border-l border-dashed border-field" style={{ left: `${share(`${year}-01-01`)}%` }} />
        {dated.map((s) => {
          const left = share(s.start);
          const width = share(s.end === null ? `${year + 1}-01-01` : addDays(s.end, 1)) - left;
          return width <= 0 ? null : (
            <span
              key={s.at}
              title={rows[s.at]!.status}
              className="absolute inset-y-1.5 flex min-w-1 items-center justify-center overflow-hidden rounded bg-accent text-fine font-medium text-on-accent ring-1 ring-surface"
              style={{ left: `${left}%`, width: `${width}%` }}
            >
              {width > 6 ? s.at + 1 : ""}
            </span>
          );
        })}
      </div>
      <div className="mt-1 flex text-fine text-muted tabular-nums">
        {Array.from({ length: count }, (_, i) => from + i).map((y) => (
          <span key={y} className="min-w-0 flex-1 overflow-visible whitespace-nowrap">
            {(year - y) % step === 0 ? y : ""}
          </span>
        ))}
      </div>
    </div>
  );
}

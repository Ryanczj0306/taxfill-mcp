import { Plus } from "lucide-react";
import { useRef } from "react";
import { Choices, DateField, Field, Input, RowCard } from "@/components/fields";
import { useNewRow } from "@/components/interview/editor";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { ReturnQuestion } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { EMPTY_LOT, lotProblem, type LotsDraft } from "@/lib/return-questions";

/** Shares day by day. What the papers show already stands above, so that nobody enters it a second time. */
export function LotsEditor({
  question,
  draft,
  onChange,
  labelledBy,
  about,
  showProblems,
}: {
  question: ReturnQuestion;
  draft: LotsDraft;
  onChange: (draft: LotsDraft, now?: boolean) => void;
  labelledBy: string;
  about: { "aria-describedby"?: string };
  showProblems: boolean;
}) {
  const { t, locale } = useI18n();
  const taken = question.id === "taken_last_year"; // how many of these shares took over a loss, not how many came
  const area = useRef<HTMLDivElement>(null);
  const focusRow = useNewRow(area, draft.rows.length);
  const set = (at: number, change: Partial<LotsDraft["rows"][number]>) =>
    onChange({ none: false, rows: draft.rows.map((row, i) => (i === at ? { ...row, ...change } : row)), done: false });
  const say = (day: string) => formatDate(day, locale);
  return (
    <div ref={area} className="space-y-4">
      {question.on_papers && question.on_papers.length > 0 && (
        <div className="rounded-lg bg-accent-soft px-3 py-2 text-small">
          <p>{t("lots.on_papers")}</p>
          <ul className="mt-1 list-disc pl-5">
            {question.on_papers.map(({ day, shares }) => (
              <li key={day}>{t("lots.lot", { day: say(day), shares })}</li>
            ))}
          </ul>
        </div>
      )}
      <Choices
        labelledBy={labelledBy}
        describedBy={about["aria-describedby"]}
        value={draft.none === null ? null : draft.none ? "none" : "some"}
        onPick={(value) =>
          value === "none"
            ? onChange({ none: true, rows: [], done: true }, true)
            : onChange({ none: false, rows: draft.rows.length > 0 ? draft.rows : [EMPTY_LOT], done: false })
        }
        options={[
          { value: "none", text: t(taken ? "lots.none_taken" : question.on_papers?.length ? "lots.no_more" : "lots.none") },
          { value: "some", text: t("lots.some") },
        ]}
      />
      {draft.none === false && (
        <>
          <ol className="space-y-3">
            {draft.rows.map((row, at) => {
              const found = lotProblem(question, row, draft.rows.slice(0, at));
              // What is typed and cannot be is said at once; what is still empty only when the person goes on.
              const wrong = found === "outside" || found === "twice" || found === "zero" || showProblems ? found : undefined;
              const dated = wrong === "day" || wrong === "outside" || wrong === "twice";
              return (
                <li key={at} data-row={at}>
                  <RowCard
                    title={t("lots.row", { n: at + 1 })}
                    onRemove={() => {
                      focusRow(-1);
                      onChange({ none: draft.rows.length > 1 ? false : null, rows: draft.rows.filter((_, i) => i !== at), done: false });
                    }}
                  >
                    <div className="grid gap-4 sm:grid-cols-2">
                      <DateField
                        label={t("lots.day")}
                        value={row.day}
                        onChange={(day) => set(at, { day })}
                        problem={!dated ? undefined
                          : wrong === "outside" ? t("lots.outside", { first: say(question.first ?? ""), last: say(question.last ?? "") })
                          : t(wrong === "twice" ? "lots.twice" : "row.problem.date")}
                      />
                      <Field label={t(taken ? "lots.shares_taken" : "lots.shares")} problem={wrong === "zero" ? t("lots.zero") : wrong === "shares" ? t("lots.bad_shares") : undefined}>
                        {(ids) => (
                          <Input
                            inputMode="decimal"
                            autoComplete="off"
                            maxLength={20}
                            value={row.shares}
                            onChange={(event) => set(at, { shares: event.target.value })}
                            className="tabular-nums"
                            {...ids}
                          />
                        )}
                      </Field>
                    </div>
                  </RowCard>
                </li>
              );
            })}
          </ol>
          <Button
            variant="outline"
            data-add
            onClick={() => {
              focusRow(draft.rows.length);
              onChange({ none: false, rows: [...draft.rows, EMPTY_LOT], done: false });
            }}
          >
            <Plus aria-hidden="true" />
            {t("lots.add")}
          </Button>
        </>
      )}
    </div>
  );
}

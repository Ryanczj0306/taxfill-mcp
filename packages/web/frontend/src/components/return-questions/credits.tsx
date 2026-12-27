import { Plus } from "lucide-react";
import { useRef } from "react";
import { DateField, Field, MoneyInput, RowCard } from "@/components/fields";
import { useNewRow } from "@/components/interview/editor";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { ReturnQuestion } from "@/lib/api";
import { formatDate, subtract } from "@/lib/format";
import { printMoney } from "@/lib/money";
import { creditProblem, EMPTY_CREDIT, sumOfCredits, type CreditsDraft } from "@/lib/return-questions";

/** The interest of a bank abroad day by day, in the currency of the account. The sum stands below, beside the interest of the
 *  entry: the calculator takes the days only when both are the same. */
export function CreditsEditor({
  question,
  draft,
  onChange,
  showProblems,
}: {
  question: ReturnQuestion;
  draft: CreditsDraft;
  onChange: (draft: CreditsDraft) => void;
  showProblems: boolean;
}) {
  const { t, locale } = useI18n();
  const area = useRef<HTMLDivElement>(null);
  const focusRow = useNewRow(area, draft.rows.length);
  const { currency = "", total } = question;
  const set = (at: number, change: Partial<CreditsDraft["rows"][number]>) =>
    onChange({ rows: draft.rows.map((row, i) => (i === at ? { ...row, ...change } : row)), done: false });
  const say = (day = "") => formatDate(day, locale);
  const sum = sumOfCredits(draft.rows);
  const rest = sum !== undefined && total !== undefined ? subtract(total, sum) : undefined;
  const same = rest !== undefined && Number(rest) === 0;
  return (
    <div ref={area} className="space-y-4">
      <ol className="space-y-3">
        {draft.rows.map((row, at) => {
          const found = creditProblem(question, row);
          // What is typed and cannot be is said at once; what is still empty only when the person goes on.
          const wrong = found === "outside" || found === "zero" || showProblems ? found : undefined;
          return (
            <li key={at} data-row={at}>
              <RowCard
                title={t("credits.row", { n: at + 1 })}
                onRemove={() => {
                  focusRow(-1);
                  onChange({ rows: draft.rows.length > 1 ? draft.rows.filter((_, i) => i !== at) : [EMPTY_CREDIT], done: false });
                }}
              >
                <div className="grid gap-4 sm:grid-cols-2">
                  <DateField
                    label={t("credits.day")}
                    value={row.day}
                    onChange={(day) => set(at, { day })}
                    problem={
                      wrong === "outside" ? t("lots.outside", { first: say(question.first), last: say(question.last) })
                      : wrong === "day" ? t("row.problem.date")
                      : undefined
                    }
                  />
                  <Field
                    label={t("credits.amount", { currency })}
                    problem={wrong === "zero" ? t("credits.zero") : wrong === "amount" ? t("doc.bad_money") : undefined}
                  >
                    {(ids) => <MoneyInput {...ids} dollars={false} value={row.amount} onValue={(amount) => set(at, { amount })} />}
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
          onChange({ rows: [...draft.rows, EMPTY_CREDIT], done: false });
        }}
      >
        <Plus aria-hidden="true" />
        {t("lots.add")}
      </Button>
      {sum !== undefined && total !== undefined && (
        <p className="text-small tabular-nums">
          {t(same ? "credits.sum_same" : "credits.sum", { sum: printMoney(sum), total: printMoney(total), currency })}
        </p>
      )}
    </div>
  );
}

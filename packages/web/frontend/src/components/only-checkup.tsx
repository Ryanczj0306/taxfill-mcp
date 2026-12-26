import type { ReactNode } from "react";
import { useApp } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { ReturnListSkeleton } from "@/components/return-list";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { AppInfo, ReturnRow } from "@/lib/api";
import { Link, returnPath } from "@/lib/router";

/** A filed return can be compared in this return: it is a checkup or an amended return, of a year that can be worked out again. */
export const canCheck = (app: AppInfo, row: Pick<ReturnRow, "kind" | "year">) =>
  row.kind !== "new" && app.years.some((y) => y.year === row.year && y.checkup === true);

/** A new return of a year whose figures are worked out here, to file or as an estimate. */
export const canPrepare = (app: AppInfo, row: Pick<ReturnRow, "kind" | "year">) =>
  row.kind === "new" && app.years.some((y) => y.year === row.year && y.goal != null);
/** It has figures, and so the calculator's questions and the forms. */
export const hasFigures = (app: AppInfo, row: Pick<ReturnRow, "kind" | "year">) => canCheck(app, row) || canPrepare(app, row);

/** The latest year with a filed return that can be checked here. */
export const checkupYear = (app: AppInfo): number | undefined =>
  app.years.filter((y) => y.checkup === true).map((y) => y.year).sort().at(-1);

export function useIsCheckup(id: string): boolean {
  const { app, returns } = useApp();
  return returns.rows?.some((row) => row.id === id && canCheck(app, row)) ?? false;
}

/** A new return with figures. */
export function useIsPrepared(id: string): boolean {
  const { app, returns } = useApp();
  return returns.rows?.some((row) => row.id === id && canPrepare(app, row)) ?? false;
}

/** Which returns have a page: those about a filed return, new ones, or both. */
const FOR = { checkup: canCheck, new: canPrepare, figures: hasFigures };
const NOT_HERE = { checkup: "checkup.not_here.body", new: "figures.not_here.new", figures: "figures.not_here.body" } as const;

/** The pages about a filed return. Typed into the address for another return, they say so and lead back. `of`: the pages of
 *  new returns, or of both. */
export function OnlyCheckup({ id, title, of = "checkup", children }: { id: string; title: string; of?: keyof typeof FOR; children: ReactNode }) {
  const { t } = useI18n();
  const { app, returns, reloadReturns } = useApp();
  const { rows, error } = returns;
  // The menu around every page of a return has the list read.
  if (rows === undefined)
    return (
      <>
        <PageHeader title={title} />
        {error !== undefined ? (
          <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reloadReturns()} />
        ) : (
          <>
            <LoadingText />
            <ReturnListSkeleton />
          </>
        )}
      </>
    );
  const row = rows.find((r) => r.id === id);
  if (row === undefined || FOR[of](app, row)) return children;
  return (
    <>
      <PageHeader title={t("checkup.not_here.title")} intro={t(NOT_HERE[of])} />
      <Button asChild variant="outline">
        <Link to={returnPath(id)}>{t("return.back_one")}</Link>
      </Button>
    </>
  );
}

import type { ReactNode } from "react";
import { useApp } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { ReturnListSkeleton } from "@/components/return-list";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { AppInfo, ReturnRow } from "@/lib/api";
import { Link, returnPath } from "@/lib/router";

/** A filed return can be compared in this return: it is a checkup, of a year that can be worked out again. */
export const canCheck = (app: AppInfo, row: Pick<ReturnRow, "kind" | "year">) =>
  row.kind === "checkup" && app.years.some((y) => y.year === row.year && y.checkup === true);

/** The latest year with a filed return that can be checked here. */
export const checkupYear = (app: AppInfo): number | undefined =>
  app.years.filter((y) => y.checkup === true).map((y) => y.year).sort().at(-1);

export function useIsCheckup(id: string): boolean {
  const { app, returns } = useApp();
  return returns.rows?.some((row) => row.id === id && canCheck(app, row)) ?? false;
}

/** The pages about a filed return. Typed into the address for another return, they say so and lead back. */
export function OnlyCheckup({ id, title, children }: { id: string; title: string; children: ReactNode }) {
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
  if (row === undefined || canCheck(app, row)) return children;
  return (
    <>
      <PageHeader title={t("checkup.not_here.title")} intro={t("checkup.not_here.body")} />
      <Button asChild variant="outline">
        <Link to={returnPath(id)}>{t("return.back_one")}</Link>
      </Button>
    </>
  );
}

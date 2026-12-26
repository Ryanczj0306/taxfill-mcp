import { useEffect, useState } from "react";
import { useApp, useReturns } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { hasFigures } from "@/components/only-checkup";
import { CreateReturnDialog } from "@/components/return-dialogs";
import { ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import type { ReturnRow } from "@/lib/api";
import { checkupPath, documentsPath, figuresPath, identityPath, navigate } from "@/lib/router";

const PATH = {
  identity: ({ id }: ReturnRow) => identityPath(id),
  documents: ({ id }: ReturnRow) => documentsPath(id),
  calculation: ({ id, kind }: ReturnRow) => (kind === "new" ? figuresPath(id) : checkupPath(id)),
};

/** An area of the menu that belongs to one return: straight to the only one, else a choice. Figures are not worked
 *  out for every year. */
export function PickReturnPage({ area }: { area: keyof typeof PATH }) {
  const { t } = useI18n();
  const { app } = useApp();
  const { rows: all, error, fresh, reload } = useReturns();
  const rows = area === "calculation" ? all?.filter((row) => hasFigures(app, row)) : all;
  const [creating, setCreating] = useState(false);
  const pathOf = PATH[area];
  const only = fresh && rows?.length === 1 ? pathOf(rows[0]!) : undefined;
  useEffect(() => {
    if (only !== undefined) navigate(only, { replace: true });
  }, [only]);

  if (error !== undefined)
    return (
      <>
        <PageHeader title={t(`nav.${area}`)} />
        <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reload()} />
      </>
    );
  if (rows === undefined || !fresh || only !== undefined)
    return (
      <>
        <PageHeader title={t(`nav.${area}`)} />
        <LoadingText />
        <ReturnListSkeleton />
      </>
    );
  if (rows.length === 0)
    return (
      <>
        <PageHeader title={t(`nav.${area}`)} />
        <Card className="px-6 py-10 text-center">
          <CardTitle>{t(area === "calculation" ? "pick.calculation.none.title" : "pick.none.title")}</CardTitle>
          <p className="mx-auto mt-2 max-w-[28rem] text-small text-muted">{t(area === "calculation" ? "pick.calculation.none.body" : "pick.none.body")}</p>
          <Button className="mt-5" aria-haspopup="dialog" onClick={() => setCreating(true)}>
            {t("returns.create")}
          </Button>
        </Card>
        <CreateReturnDialog open={creating} onClose={() => setCreating(false)} initialKind="new" />
      </>
    );
  return (
    <>
      <PageHeader title={t(`pick.${area}.title`)} intro={t(area === "calculation" ? "pick.calculation.intro" : "pick.intro")} />
      <ReturnList rows={rows} pathOf={pathOf} />
    </>
  );
}

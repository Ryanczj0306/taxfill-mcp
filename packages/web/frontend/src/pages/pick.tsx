import { useEffect, useState } from "react";
import { useReturns } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { CreateReturnDialog } from "@/components/return-dialogs";
import { ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import { documentsPath, identityPath, navigate } from "@/lib/router";

/** Identity and Documents in the menu: straight to the only return, else a choice of one. */
export function PickReturnPage({ area }: { area: "identity" | "documents" }) {
  const { t } = useI18n();
  const { rows, error, fresh, reload } = useReturns();
  const [creating, setCreating] = useState(false);
  const pathOf = area === "identity" ? identityPath : documentsPath;
  const only = fresh && rows?.length === 1 ? rows[0]!.id : undefined;
  useEffect(() => {
    if (only !== undefined) navigate(pathOf(only), { replace: true });
  }, [only, pathOf]);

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
          <CardTitle>{t("pick.none.title")}</CardTitle>
          <p className="mx-auto mt-2 max-w-[28rem] text-small text-muted">{t("pick.none.body")}</p>
          <Button className="mt-5" aria-haspopup="dialog" onClick={() => setCreating(true)}>
            {t("returns.create")}
          </Button>
        </Card>
        <CreateReturnDialog open={creating} onClose={() => setCreating(false)} />
      </>
    );
  return (
    <>
      <PageHeader title={t(`pick.${area}.title`)} intro={t("pick.intro")} />
      <ReturnList rows={rows} pathOf={pathOf} />
    </>
  );
}

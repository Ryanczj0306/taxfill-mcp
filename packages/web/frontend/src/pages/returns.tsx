import { ArrowLeft, Plus } from "lucide-react";
import { useState } from "react";
import { useApp, useReturns } from "@/app-context";
import { ArrowText, BulletList, ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { CreateReturnDialog, DeleteReturnDialog } from "@/components/return-dialogs";
import { EstimateBadge, ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import type { ReturnRow } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { Link, navigate } from "@/lib/router";
import { returnTitle, stageText } from "@/lib/text";

export function ReturnsPage() {
  const { t } = useI18n();
  const { rows, error, reload } = useReturns();
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHeader
        title={t("returns.title")}
        intro={t("returns.intro")}
        aside={
          <Button aria-haspopup="dialog" onClick={() => setCreating(true)}>
            <Plus aria-hidden="true" />
            {t("returns.create")}
          </Button>
        }
      />
      <div className="space-y-4">
        {error !== undefined && (
          <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reload()} />
        )}
        {rows === undefined && error === undefined && (
          <>
            <LoadingText />
            <ReturnListSkeleton />
          </>
        )}
        {rows && <ReturnList rows={rows} canDelete />}
        {rows?.length === 0 && (
          <Card className="px-6 py-12 text-center">
            <CardTitle>{t("returns.empty.title")}</CardTitle>
            <p className="mx-auto mt-2 max-w-[28rem] text-small text-muted">{t("returns.empty.body")}</p>
            <Button asChild variant="outline" className="mt-5">
              <Link to="/practice/1">{t("home.practice.action")}</Link>
            </Button>
          </Card>
        )}
      </div>
      <CreateReturnDialog open={creating} onClose={() => setCreating(false)} />
    </>
  );
}

export function ReturnPage({ id }: { id: string }) {
  const { t } = useI18n();
  const { rows, error, fresh, reload } = useReturns();
  const row = rows?.find((r) => r.id === id);

  if (row) return <ReturnDetail row={row} />;
  if (error !== undefined)
    return (
      <>
        <PageHeader title={t("returns.title")} />
        <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reload()} />
      </>
    );
  if (rows === undefined || !fresh)
    return (
      <>
        <PageHeader title={t("returns.title")} />
        <LoadingText />
        <ReturnListSkeleton />
      </>
    );
  return (
    <>
      <PageHeader title={t("return.missing.title")} intro={t("return.missing.body")} />
      <Button asChild variant="outline">
        <Link to="/returns">{t("return.back")}</Link>
      </Button>
    </>
  );
}

function ReturnDetail({ row }: { row: ReturnRow }) {
  const { t, locale } = useI18n();
  const { app } = useApp();
  const [deleting, setDeleting] = useState(false);
  const estimate = app.years.some((y) => y.year === row.year && y.status === "planning_only");
  return (
    <>
      <Link
        to="/returns"
        className="mb-4 inline-flex items-center gap-1.5 py-1 text-small text-accent underline-offset-4 hover:underline"
      >
        <ArrowLeft aria-hidden="true" className="size-4" />
        {t("return.back")}
      </Link>
      <PageHeader
        title={returnTitle(t, row)}
        aside={
          <Button variant="danger-ghost" aria-haspopup="dialog" onClick={() => setDeleting(true)}>
            {t("returns.delete")}
          </Button>
        }
      />
      <div className="space-y-6">
        <div className="-mt-4 flex flex-wrap items-center gap-x-8 gap-y-2 text-small">
          <dl className="flex flex-wrap items-center gap-x-8 gap-y-2">
            <div className="flex gap-2">
              <dt className="text-muted">{t("return.status")}</dt>
              <dd>{stageText(t, row.stage)}</dd>
            </div>
            {row.updated && (
              <div className="flex gap-2">
                <dt className="text-muted">{t("return.updated")}</dt>
                <dd>{formatDate(row.updated, locale)}</dd>
              </div>
            )}
          </dl>
          <EstimateBadge year={row.year} />
        </div>
        {estimate && <Alert>{t("return.estimate")}</Alert>}
        <div className="grid gap-4 md:grid-cols-2">
          <Card className="space-y-4">
            <CardTitle>{t("return.now")}</CardTitle>
            <BulletList items={[t("return.now.saved"), t("return.now.practice")]} />
            <Button asChild>
              <Link to="/practice/1">
                <ArrowText>{t("return.practice")}</ArrowText>
              </Link>
            </Button>
          </Card>
          <Card className="space-y-4 bg-transparent">
            <CardTitle>{t("return.later")}</CardTitle>
            <p className="text-muted">{t(`return.later.${row.kind}`)}</p>
          </Card>
        </div>
        <p className="text-small text-muted">{t("return.none_yet")}</p>
      </div>
      <DeleteReturnDialog
        row={deleting ? row : undefined}
        onClose={() => setDeleting(false)}
        onDeleted={() => navigate("/returns", { replace: true })}
      />
    </>
  );
}

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/app-context";
import type { LineRef } from "@/components/checkup/types";
import { ArrowText, ErrorNote, LoadingText, PageHeader, UpLink, useWay, WayLink } from "@/components/common";
import { Entered } from "@/components/filed/entered";
import { HistoryForm } from "@/components/filed/history-form";
import { ImportPdf } from "@/components/filed/import-pdf";
import { LinesForm } from "@/components/filed/lines-form";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n } from "@/i18n";
import { formKey } from "@/i18n/lines";
import { api, ApiError, type FiledRecord } from "@/lib/api";
import { DRAFT, filedDrafts, historyDrafts, isAnswered, isRead } from "@/lib/filed";
import { filedPath, Link, navigate, questionsPath, type Back } from "@/lib/router";
import { BackToReturn } from "@/pages/interview";

function useFiled(id: string) {
  const [record, setRecord] = useState<FiledRecord>();
  const [error, setError] = useState<unknown>();
  const reload = useCallback(async () => {
    const next = await api.filed(id);
    setRecord(next);
    setError(undefined);
    return next;
  }, [id]);
  const load = useCallback(() => void reload().catch(setError), [reload]);
  useEffect(load, [load]);
  return { record, error, setRecord, reload, load };
}

/** The return that was filed: how to enter it, its lines, and what happened to it afterwards. */
export function FiledPage({ id, part, lines, back }: { id: string; part?: "lines" | "history"; lines?: LineRef[]; back?: Back }) {
  const { t } = useI18n();
  const { returns } = useApp();
  const { record, error, setRecord, reload, load } = useFiled(id);
  const year = returns.rows?.find((row) => row.id === id)?.year;
  const draft = filedDrafts.get(id, DRAFT);
  const read = draft !== undefined && isRead(draft);
  const title = t(part === "history" ? "history.title" : part !== "lines" ? "checkup.part.filed" : read ? "filed.lines.title" : "filed.typed.title");

  let page;
  if (error !== undefined && !record)
    page = (
      <>
        <PageHeader title={title} />
        {error instanceof ApiError && error.code === "filed_damaged" ? (
          <Damaged id={id} onDone={load} />
        ) : (
          <ErrorNote error={error} title={t("filed.load_failed")} onRetry={load} />
        )}
      </>
    );
  else if (!record || year === undefined)
    page = (
      <>
        <PageHeader title={title} />
        <LoadingText />
        <Skeleton className="h-64 rounded-2xl" />
      </>
    );
  else if (part === "lines")
    page = <LinesForm id={id} year={year} record={record} onRecord={setRecord} reload={reload} lines={lines} back={back} />;
  else if (part === "history") page = <HistoryForm id={id} year={year} record={record} onRecord={setRecord} reload={reload} back={back} />;
  else page = <Start id={id} year={year} record={record} onDeleted={load} back={back} />;
  return (
    <>
      {part === undefined ? (
        <BackToReturn id={id} back={back} />
      ) : (
        <UpLink id={id} back={back} to={filedPath(id)}>
          {t("checkup.part.filed")}
        </UpLink>
      )}
      {page}
    </>
  );
}

function Start({
  id,
  year,
  record,
  onDeleted,
  back,
}: {
  id: string;
  year: number;
  record: FiledRecord;
  onDeleted: () => void;
  back?: Back;
}) {
  const { t } = useI18n();
  const way = useWay(id, back);
  const [removing, setRemoving] = useState(false);
  const { filed, history } = record;
  const begun = filedDrafts.get(id, DRAFT) !== undefined;
  const answered = isAnswered(history);
  return (
    <>
      <PageHeader title={t("checkup.part.filed")} intro={t("filed.intro")} />
      <div className="space-y-6">
        {begun && (
          <Alert>
            <p className="font-semibold">{t("filed.begun.title")}</p>
            <p>{t("filed.begun.body")}</p>
            <Button asChild className="mt-3">
              <Link to={filedPath(id, "lines")}>{t("filed.begun.action")}</Link>
            </Button>
          </Alert>
        )}
        {filed && (
          <Card className="space-y-4">
            <CardTitle>{filed.form && t(keyOr(`form.${formKey(filed.form)}`, "form.other"))}</CardTitle>
            <Entered record={record} />
            <div className="flex flex-wrap items-center gap-3">
              <Button asChild variant={begun ? "outline" : "primary"}>
                <Link to={filedPath(id, "lines")}>{t(filed.to_confirm.length > 0 ? "filed.lines.go_confirm" : "filed.lines.go")}</Link>
              </Button>
              <Button variant="danger-ghost" aria-haspopup="dialog" onClick={() => setRemoving(true)}>
                {t("filed.delete")}
              </Button>
            </div>
          </Card>
        )}
        <Card className="space-y-3">
          <CardTitle>{t(filed ? "filed.import.again" : "filed.import.title")}</CardTitle>
          <p>{t("filed.import.body", { year })}</p>
          <p className="text-small text-muted">{t("filed.import.schedules")}</p>
          <ImportPdf id={id} year={year} record={record} primary={!filed && !begun} />
        </Card>
        {!filed && (
          <Card className="space-y-3">
            <CardTitle>{t("filed.typed.title")}</CardTitle>
            <p>{t("filed.typed.how")}</p>
            <Button asChild variant="outline">
              <Link to={filedPath(id, "lines")}>
                <ArrowText>{t("filed.typed.action")}</ArrowText>
              </Link>
            </Button>
          </Card>
        )}
        <Card className="space-y-3">
          <CardTitle>{t("history.title")}</CardTitle>
          <p>{t(answered ? "history.some" : "history.none")}</p>
          {historyDrafts.get(id, DRAFT) !== undefined && <p className="text-small font-medium">{t("doc.unsaved")}</p>}
          <Button asChild variant="outline">
            <Link to={filedPath(id, "history")}>{t(answered ? "history.change" : "history.open")}</Link>
          </Button>
        </Card>
        {filed && (
          <p>
            <WayLink way={way(questionsPath(id), "checkup.part.questions")} />
          </p>
        )}
      </div>
      <DeleteDialog id={id} open={removing} onClose={() => setRemoving(false)} onDeleted={onDeleted} />
    </>
  );
}

function DeleteDialog({ id, open, onClose, onDeleted }: { id: string; open: boolean; onClose: () => void; onDeleted: () => void }) {
  const { t } = useI18n();
  const { announce } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const remove = async () => {
    setBusy(true);
    setError(undefined);
    try {
      await api.deleteFiled(id);
      filedDrafts.drop(id, DRAFT);
      historyDrafts.drop(id, DRAFT);
      onClose();
      onDeleted();
      announce(t("filed.deleted"));
      navigate(filedPath(id), { replace: true });
      setTimeout(() => document.querySelector<HTMLElement>("main h1")?.focus());
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onClose={() => !busy && onClose()} title={t("filed.delete.title")}>
      <div className="space-y-4">
        <p>{t("filed.delete.body")}</p>
        {error !== undefined && <ErrorNote error={error} />}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" onClick={() => void remove()} disabled={busy}>
            {busy ? t("delete.busy") : t("filed.delete.confirm")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Damaged({ id, onDone }: { id: string; onDone: () => void }) {
  const { t } = useI18n();
  const [asking, setAsking] = useState(false);
  return (
    <Alert tone="error" role="alert">
      <p className="font-semibold">{t("filed.damaged.title")}</p>
      <p>{t("code.filed_damaged")}</p>
      <Button variant="danger-ghost" className="-ml-4 mt-2" aria-haspopup="dialog" onClick={() => setAsking(true)}>
        {t("filed.delete")}
      </Button>
      <DeleteDialog id={id} open={asking} onClose={() => setAsking(false)} onDeleted={onDone} />
    </Alert>
  );
}

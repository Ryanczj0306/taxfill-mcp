import { FileUp } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ErrorNote, useAfterDraw } from "@/components/common";
import { makeWords } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { keyOr, useI18n } from "@/i18n";
import { api, ApiError, type FiledRecord, type Preview } from "@/lib/api";
import { adds, baseOf, DRAFT, draftFrom, filedDrafts, replaced, withPreview } from "@/lib/filed";
import { filedPath, navigate } from "@/lib/router";

/** As the route takes it. Checked here too: a server that stops reading a large file looks like one that is gone. */
const MAX_MB = 20;

/** The bytes of the chosen file, or nothing where the browser may not open it or it has been moved. */
const bytesOf = (file: File) =>
  file.arrayBuffer().then(
    (bytes) => new Blob([bytes], { type: "application/pdf" }),
    () => undefined,
  );

/** Reads a PDF into an unsaved draft and opens it line by line. Nothing is saved before the person says so there. */
export function ImportPdf({ id, year, record, primary = false }: { id: string; year: number; record: FiledRecord; primary?: boolean }) {
  const { t, locale } = useI18n();
  /** Kept for a second reading: by then the file may have been changed or moved. */
  const [pdf, setPdf] = useState<Blob>();
  const [busy, setBusy] = useState<"reading" | "downloading">();
  const [error, setError] = useState<unknown>();
  const [found, setFound] = useState<Preview>();
  const input = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const problem = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  // What is under way ends with this page: the server then stops reading too.
  const work = useRef<AbortController>(undefined);
  useEffect(() => () => work.current?.abort(), []);
  const working = busy !== undefined;
  // The button that had the focus is disabled now, and the browser would drop the focus.
  useEffect(() => {
    if (working) cancel.current?.focus();
  }, [working]);
  const words = makeWords(t, locale, { id, year, documents: [] });

  const before = () => filedDrafts.get(id, DRAFT) ?? (record.filed ? draftFrom(record.filed, baseOf(record)) : undefined);
  const open = (preview: Preview, old = before()) => {
    filedDrafts.keep(id, DRAFT, withPreview(old, preview, baseOf(record)));
    navigate(filedPath(id, "lines"));
  };
  const fail = (caught: unknown) => {
    setError(caught);
    after(() => problem.current?.focus());
  };
  const again = () => after(() => button.current?.focus());
  const stop = () => {
    work.current?.abort();
    setBusy(undefined);
    again();
  };
  const read = async (from: File | Blob, blanks?: string[]) => {
    const { signal } = (work.current = new AbortController());
    setError(undefined);
    if (from.size > MAX_MB * 1024 * 1024)
      return fail(new ApiError("pdf_too_large", 413, { reason: "too_big", limit_mb: MAX_MB }));
    try {
      if (blanks) {
        setBusy("downloading");
        await api.downloadBlanks(blanks, signal);
      }
      setBusy("reading");
      const bytes = from instanceof File ? await bytesOf(from) : from;
      if (signal.aborted) return;
      setPdf(bytes);
      if (!bytes) throw new ApiError("pdf_not_readable", 0, { reason: "file_missing" });
      const preview = await api.importFiled(id, bytes, signal);
      if (signal.aborted) return;
      setBusy(undefined);
      const old = before();
      if (!old || (adds(old, preview) && replaced(old, preview).length === 0)) open(preview);
      else setFound(preview);
    } catch (caught) {
      if (signal.aborted) return;
      setBusy(undefined);
      fail(caught);
    }
  };
  /** The return stays as it was entered. The dialog gives the focus back to a button that is gone by now. */
  const keep = () => {
    setFound(undefined);
    again();
  };
  /** Schedules alone would be replaced, and not the whole return. */
  const old = found && before();
  const schedules = old && adds(old, found) ? words.join(replaced(old, found).map(words.form)) : undefined;
  const blanks = error instanceof ApiError && error.code === "blank_needed" && Array.isArray(error.params.forms) ? (error.params.forms as string[]) : undefined;
  // The reader's own reason says more than the kind of refusal it leads to.
  const reason = error instanceof ApiError ? error.params.reason : undefined;
  const said =
    error instanceof ApiError && typeof reason === "string" && keyOr(`read.${reason}`, "read.other") !== "read.other"
      ? words.say("read", { code: reason, params: error.params })
      : undefined;

  return (
    <div>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        hidden
        data-testid="pdf"
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          // The same file can be chosen again after a problem.
          event.target.value = "";
          if (chosen) void read(chosen);
        }}
      />
      <div className="flex flex-wrap gap-2">
        <Button ref={button} variant={primary ? "primary" : "outline"} disabled={working} onClick={() => input.current?.click()}>
          <FileUp aria-hidden="true" />
          {t(busy === "reading" ? "filed.import.busy" : "filed.import.action")}
        </Button>
        {working && (
          <Button ref={cancel} variant="outline" onClick={stop}>
            {t("common.cancel")}
          </Button>
        )}
      </div>
      <p role="status" className="mt-2 text-small text-muted empty:hidden">
        {busy === "reading" && t("filed.import.wait")}
        {busy === "downloading" && t("filed.blanks.busy")}
      </p>
      <div ref={problem} tabIndex={-1} className="mt-4 outline-none empty:hidden">
        {error !== undefined && !working &&
          (blanks ? (
            <Alert>
              <p className="font-semibold">{t("filed.blanks.title")}</p>
              <p>{t("filed.blanks.body")}</p>
              <p className="mt-2">{t("filed.blanks.forms", { forms: words.join(blanks.map(words.form)) })}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button onClick={() => pdf && void read(pdf, blanks)}>{t("filed.blanks.action")}</Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    setError(undefined);
                    again();
                  }}
                >
                  {t("common.cancel")}
                </Button>
              </div>
            </Alert>
          ) : said ? (
            <Alert tone="error" role="alert">
              <p className="font-semibold">{t("filed.import.failed")}</p>
              <p>{said}</p>
            </Alert>
          ) : (
            <ErrorNote error={error} title={t("filed.import.failed")} onRetry={pdf && (() => void read(pdf))} />
          ))}
      </div>
      <Dialog
        open={found !== undefined}
        onClose={keep}
        title={schedules ? t("filed.replace.schedules.title", { forms: schedules }) : t("filed.replace.title")}
      >
        <p>{t(schedules ? "filed.replace.schedules.body" : "filed.replace.body")}</p>
        <div className="mt-5 flex flex-wrap justify-end gap-3">
          <Button variant="outline" onClick={keep}>
            {t("common.cancel")}
          </Button>
          <Button onClick={() => found && open(found)}>{t("filed.replace.action")}</Button>
        </div>
      </Dialog>
    </div>
  );
}

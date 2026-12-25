import { useEffect, useRef, useState } from "react";
import { ErrorNote } from "@/components/common";
import type { Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { api, ApiError } from "@/lib/api";

export const blanksIn = (error: unknown): string[] | undefined =>
  error instanceof ApiError && error.code === "blank_needed" && Array.isArray(error.params.forms) ? (error.params.forms as string[]) : undefined;

/** The official blank forms are not on this computer yet. They are fetched only after a yes. */
export function BlankForms({ forms, form, onDone }: { forms: string[]; form: Words["form"]; onDone: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const work = useRef<AbortController>(undefined);
  useEffect(() => () => work.current?.abort(), []);
  const load = async () => {
    const { signal } = (work.current = new AbortController());
    setBusy(true);
    setError(undefined);
    try {
      await api.downloadBlanks(forms, signal);
      if (!signal.aborted) onDone();
    } catch (caught) {
      if (!signal.aborted) setError(caught);
    }
    if (!signal.aborted) setBusy(false);
  };
  return (
    <div className="space-y-3">
      <Alert>
        <p className="font-semibold">{t("filed.blanks.title")}</p>
        <p>{t("export.blanks.body")}</p>
        <p className="mt-2">{t("filed.blanks.forms", { forms: [...new Set(forms.map(form))].join(t("list.separator")) })}</p>
        <Button className="mt-3" disabled={busy} onClick={() => void load()}>
          {t("filed.blanks.action")}
        </Button>
        <p role="status" className="mt-2 text-muted empty:hidden">
          {busy && t("filed.blanks.busy")}
        </p>
      </Alert>
      {error !== undefined && <ErrorNote error={error} />}
    </div>
  );
}

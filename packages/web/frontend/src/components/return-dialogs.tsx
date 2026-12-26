import { useEffect, useId, useState, type ComponentProps, type FormEvent, type ReactNode } from "react";
import { useApp } from "@/app-context";
import { BulletList, ErrorNote } from "@/components/common";
import { Field, Select } from "@/components/fields";
import { forgetTold } from "@/components/export/told";
import { forgetPictures } from "@/components/forms/picture";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useI18n } from "@/i18n";
import { api, ApiError, type ReturnKind, type ReturnRow, type YearInfo } from "@/lib/api";
import { forgetDrafts } from "@/lib/drafts";
import { forgetInterviews } from "@/lib/interview-store";
import { forgetPaper } from "@/lib/paper-questions";
import { forgetReturnQuestions } from "@/lib/return-questions";
import { Link, navigate, returnPath } from "@/lib/router";
import { returnTitle } from "@/lib/text";

const KINDS = ["new", "checkup", "amend"] as const;

/** The years with something to do here. One with estimates only has no filed return, so there is nothing to check or amend. */
export function yearsFor(kind: ReturnKind, years: YearInfo[]): YearInfo[] {
  return years.filter((y) => (kind === "new" ? y.goal || y.status === "planning_only" : y.checkup === true)).sort((a, b) => b.year - a.year);
}

export function useCreateReturn() {
  const { announce, reloadReturns } = useApp();
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const create = async (year: number, kind: ReturnKind) => {
    setBusy(true);
    setError(undefined);
    try {
      const row = await api.createReturn(year, kind);
      await reloadReturns();
      announce(t("returns.created", { title: returnTitle(t, row) }));
      navigate(returnPath(row.id));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };
  return { create, busy, error, clearError: () => setError(undefined) };
}

/** Leads to a return of this kind: the one already started, or a new one. My returns can still make another. The page
 *  around it reads the list (`useReturns`). */
export function ReturnButton({
  year,
  kind,
  creating: { create, busy },
  label,
  children,
  ...look
}: {
  year: number;
  kind: ReturnKind;
  /** One for all the buttons of a page. */
  creating: ReturnType<typeof useCreateReturn>;
  /** `there`: whether the return exists already. */
  label?: (there: boolean) => string;
  children: (there: boolean) => ReactNode;
} & Pick<ComponentProps<typeof Button>, "variant" | "className">) {
  const { rows, error } = useApp().returns;
  const existing = rows?.find((row) => row.year === year && row.kind === kind);
  return existing ? (
    <Button asChild {...look}>
      <Link to={returnPath(existing.id)} aria-label={label?.(true)}>
        {children(true)}
      </Link>
    </Button>
  ) : (
    <Button
      {...look}
      disabled={busy || (rows === undefined && error === undefined)}
      aria-label={label?.(false)}
      onClick={() => void create(year, kind)}
    >
      {children(false)}
    </Button>
  );
}

export function CreateReturnDialog({
  open,
  onClose,
  initialKind = "new",
}: {
  open: boolean;
  onClose: () => void;
  initialKind?: ReturnKind;
}) {
  const { t } = useI18n();
  return (
    <Dialog open={open} onClose={onClose} title={t("create.title")}>
      <CreateForm initialKind={initialKind} onClose={onClose} />
    </Dialog>
  );
}

function CreateForm({ initialKind, onClose }: { initialKind: ReturnKind; onClose: () => void }) {
  const { t } = useI18n();
  const { app, returns } = useApp();
  const id = useId();
  const [kind, setKind] = useState<ReturnKind>(initialKind);
  const [picked, setPicked] = useState<number>();
  const { create, busy, error } = useCreateReturn();
  const years = yearsFor(kind, app.years);
  const year = years.some((y) => y.year === picked) ? picked : years[0]?.year;
  const started = (of: ReturnKind) => returns.rows?.find((row) => row.year === year && row.kind === of);
  // A checkup can make the amended return too: nobody has to type the same return again.
  const same = started(kind);
  const there = same ?? (kind === "amend" ? started("checkup") : undefined);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (year !== undefined && !busy) void create(year, kind);
  };
  return (
    <form onSubmit={submit} className="space-y-5">
      <fieldset>
        <legend className="mb-2 text-small font-medium">{t("create.kind")}</legend>
        <div className="space-y-2">
          {KINDS.map((option) => (
            <label
              key={option}
              className="flex gap-3 rounded-xl border border-line px-4 py-3 has-checked:border-accent has-checked:bg-accent-soft"
            >
              <input
                type="radio"
                name={`${id}-kind`}
                value={option}
                checked={kind === option}
                data-focus-first={kind === option || undefined}
                onChange={() => setKind(option)}
                className="mt-1 size-4 shrink-0 accent-accent"
              />
              <span>
                <span className="block text-small font-medium">{t(`create.kind.${option}`)}</span>
                <span className="block text-fine text-muted">{t(`create.kind.${option}_hint`)}</span>
              </span>
            </label>
          ))}
        </div>
        {kind === "amend" && <p className="mt-2 text-small">{t("create.amend_ready")}</p>}
      </fieldset>
      <Field label={t("create.year")} hint={t("create.year_hint")}>
        {(ids) => (
          <Select value={year} onChange={(event) => setPicked(Number(event.target.value))} {...ids}>
            {years.map((y) => (
              <option key={y.year} value={y.year}>
                {y.status === "planning_only" ? t("create.year_estimate", { year: y.year }) : y.year}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {years.length < app.years.length && <p className="text-fine text-muted">{t("create.years_only", { years: years.map((y) => y.year).join(t("list.separator")) })}</p>}
      {there && (
        <div className="rounded-xl bg-accent-soft px-4 py-3 text-small">
          <p>{t(same ? "create.there" : "create.there_checkup", { title: returnTitle(t, there) })}</p>
          <Link to={returnPath(there.id)} className="inline-block py-2 text-accent underline underline-offset-4">
            {t("create.open", { title: returnTitle(t, there) })}
          </Link>
        </div>
      )}
      {error !== undefined && <ErrorNote error={error} />}
      <div className="flex flex-wrap justify-end gap-3">
        <Button variant="outline" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={busy || year === undefined}>
          {t(busy ? "create.busy" : there ? "create.another" : "create.submit")}
        </Button>
      </div>
    </form>
  );
}

const forgetReturn = (id: string) => {
  forgetInterviews(id);
  forgetReturnQuestions(id);
  forgetPaper(id);
};

/** The same for every return and for what TaxFill keeps beside them. */
export function DeleteAllDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useI18n();
  const { announce, reloadReturns, returns } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => setError(undefined), [open]);
  const remove = async () => {
    const ids = (returns.rows ?? []).map((row) => row.id);
    setBusy(true);
    setError(undefined);
    const failed: unknown = await api.deleteAll().then(
      () => undefined,
      (caught) => caught,
    );
    // Where one could not be deleted, the others are gone, and with them what this page knows of them.
    const left = failed === undefined ? [] : await api.returns().then((rows) => rows.map((row) => row.id), () => ids);
    const gone = ids.filter((id) => !left.includes(id));
    gone.forEach(forgetDrafts);
    await reloadReturns();
    gone.forEach(forgetReturn);
    forgetPictures();
    forgetTold();
    setBusy(false);
    setError(failed);
    if (failed !== undefined) return;
    onClose();
    announce(t("delete.all.done"));
  };
  return (
    <Dialog open={open} onClose={() => !busy && onClose()} title={t("delete.all.title")}>
      <div className="space-y-4">
        <p>{t("delete.body")}</p>
        <BulletList items={[t("delete.all.item.returns"), t("delete.all.item.rest")]} />
        <p className="text-small text-muted">{t("delete.all.keep")}</p>
        {error !== undefined && <ErrorNote error={error} />}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" onClick={() => void remove()} disabled={busy}>
            {busy ? t("delete.busy") : t("delete.confirm")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

/** Asks before deleting, and says what goes. `row` undefined means closed. */
export function DeleteReturnDialog({
  row,
  onClose,
  onDeleted,
}: {
  row: ReturnRow | undefined;
  onClose: () => void;
  onDeleted: () => void;
}) {
  const { t } = useI18n();
  const { announce, reloadReturns } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => setError(undefined), [row]);
  const gone = error instanceof ApiError && error.code === "not_found";
  const title = row && returnTitle(t, row);

  const close = () => {
    if (busy) return;
    onClose();
    if (!gone) return;
    // Deleted in another window: the list here still shows it.
    void reloadReturns();
    onDeleted();
  };
  const remove = async () => {
    if (!row) return;
    setBusy(true);
    setError(undefined);
    try {
      await api.deleteReturn(row.id);
      forgetDrafts(row.id);
      await reloadReturns();
      // Not before: a page of this return that is still open would read its answers once more.
      forgetReturn(row.id);
      forgetPictures();
      forgetTold();
      onClose();
      onDeleted();
      announce(t("returns.deleted", { title: returnTitle(t, row) }));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={row !== undefined}
      onClose={close}
      title={title && t(gone ? "delete.gone_title" : "delete.title", { title })}
      label={t("returns.delete")}
    >
      {gone ? (
        <div className="space-y-4" role="alert">
          <p>{t("delete.gone")}</p>
          <div className="flex justify-end pt-2">
            <Button autoFocus onClick={close}>
              {t("common.close")}
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <p>{t("delete.body")}</p>
          <BulletList items={[t("delete.item.files"), t("delete.item.progress")]} />
          <p className="text-small text-muted">{t("delete.keep")}</p>
          {error !== undefined && <ErrorNote error={error} />}
          <div className="flex flex-wrap justify-end gap-3 pt-2">
            <Button variant="outline" onClick={close} disabled={busy}>
              {t("common.cancel")}
            </Button>
            <Button variant="danger" onClick={() => void remove()} disabled={busy}>
              {busy ? t("delete.busy") : t("delete.confirm")}
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}

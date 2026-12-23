import { useEffect, useId, useState, type ComponentProps, type FormEvent, type ReactNode } from "react";
import { useApp } from "@/app-context";
import { BulletList, ErrorNote } from "@/components/common";
import { Field, Select } from "@/components/fields";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useI18n } from "@/i18n";
import { api, ApiError, type ReturnKind, type ReturnRow, type YearInfo } from "@/lib/api";
import { forgetDrafts } from "@/lib/drafts";
import { forgetInterviews } from "@/lib/interview-store";
import { forgetReturnQuestions } from "@/lib/return-questions";
import { Link, navigate, returnPath } from "@/lib/router";
import { returnTitle } from "@/lib/text";

const KINDS = ["new", "checkup", "amend"] as const;

/** A year with estimates only has no filed return, so there is nothing to check or amend. */
export function yearsFor(kind: ReturnKind, years: YearInfo[]): YearInfo[] {
  return years.filter((y) => kind === "new" || y.status === "filing").sort((a, b) => b.year - a.year);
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
  const checkable = years.find((y) => y.year === year)?.checkup === true;
  // The draft of Form 1040-X comes out of the checkup, so such a year is amended there.
  const instead = kind === "amend" && checkable;
  const named = { year: year ?? "" };
  const started = returns.rows?.find((row) => row.year === year && row.kind === "checkup");

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (year === undefined || busy) return;
    if (instead && started) navigate(returnPath(started.id));
    else void create(year, instead ? "checkup" : kind);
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
        {instead ? (
          <p className="mt-2 text-small">{t("home.amend.use_checkup", named)}</p>
        ) : (
          !(kind === "checkup" && checkable) && <p className="mt-2 text-fine text-muted">{t("home.not_built")}</p>
        )}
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
      {error !== undefined && <ErrorNote error={error} />}
      <div className="flex flex-wrap justify-end gap-3">
        <Button variant="outline" onClick={onClose}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={busy || year === undefined}>
          {t(busy ? "create.busy" : instead ? "create.open_checkup" : "create.submit", named)}
        </Button>
      </div>
    </form>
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
      forgetInterviews(row.id);
      forgetReturnQuestions(row.id);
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

import { ArrowLeft, CircleAlert, CircleCheck, CircleDashed, ExternalLink, FileText, Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp } from "@/app-context";
import { ErrorNote, LoadingText, NextPart, PageHeader } from "@/components/common";
import { DocumentForm, draftFrom, FORM_ID, isChanged, OtherVersion } from "@/components/documents/document-form";
import { More } from "@/components/fields";
import { useIsCheckup } from "@/components/only-checkup";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n } from "@/i18n";
import { api, ApiError, type DocumentInput, type DocumentKind, type DocumentList, type TaxDocument } from "@/lib/api";
import { draftOf, draftsIn, dropDraft, keepDraft, newDraft, type FormDraft } from "@/lib/document-drafts";
import { formatMoney, safeUrl } from "@/lib/format";
import { isMarried } from "@/lib/interview";
import { kindForYear } from "@/lib/paper";
import { documentsPath, filedPath, Link, navigate } from "@/lib/router";
import { BackToReturn } from "@/pages/interview";

/** The five kinds most people get; the server lists them first. */
const COMMON = 5;
const MAIN_BOX: Record<string, string> = { "W-2": "1", "1042-S": "2", "1099-INT": "1", "1099-DIV": "1a", "1099-B": "1d" };

type T = ReturnType<typeof useI18n>["t"];
const kindName = (t: T, kind: string) => t(keyOr(`kindname.${kind}`, "kindname.other"));
/** A form goes by its number, a pay stub by its name. */
const formName = (t: T, kind: string) => (/\d/.test(kind) ? kind : kindName(t, kind));
const titleOf = (t: T, { kind, payer }: Pick<TaxDocument, "kind" | "payer">) =>
  payer ? t("doc.title", { kind: formName(t, kind), payer }) : formName(t, kind);

type Loaded = { list?: DocumentList; kinds?: DocumentKind[]; married: boolean; error?: unknown };

function useDocuments(id: string) {
  const [state, setState] = useState<Loaded>({ married: false });
  const load = useCallback(async () => {
    try {
      const [list, kinds, interview] = await Promise.all([
        api.documents(id),
        api.documentKinds(),
        // For whose document it is and how that year's paper numbers its boxes: the page works without it.
        api.interview(id).catch(() => undefined),
      ]);
      const used = (kind: string) =>
        new Set(list.documents.flatMap((d) => (d.kind === kind ? Object.keys(d.boxes) : [])));
      setState({
        list,
        kinds: interview ? kinds.map((k) => kindForYear(k, interview.year, used(k.kind))) : kinds,
        married: interview !== undefined && isMarried(interview),
      });
    } catch (error) {
      setState((before) => ({ ...before, error }));
    }
  }, [id]);
  useEffect(() => void load(), [load]);
  return { ...state, load };
}

export function DocumentsPage({ id, doc, kind }: { id: string; doc?: string; kind?: string }) {
  const { t } = useI18n();
  const { list, kinds, married, error, load } = useDocuments(id);
  // Said once, on the page a save or a deletion leads to.
  const [saved, setSaved] = useState<string>();

  let page;
  if (error !== undefined) {
    const damaged = error instanceof ApiError && error.code === "document_damaged" ? error.params.id : undefined;
    page = (
      <>
        <PageHeader title={t("nav.documents")} />
        {typeof damaged === "string" ? (
          <Damaged id={id} doc={damaged} onDone={load} />
        ) : (
          <ErrorNote error={error} title={t("doc.load_failed")} onRetry={() => void load()} />
        )}
      </>
    );
  } else if (!list || !kinds)
    page = (
      <>
        <PageHeader title={t("nav.documents")} />
        <LoadingText />
        <Skeleton className="h-48 rounded-2xl" />
      </>
    );
  else if (doc === undefined) page = <DocumentsList id={id} list={list} kinds={kinds} onDeleted={load} />;
  else if (doc === "new" && kind === undefined) page = <Picker id={id} kinds={kinds} />;
  else {
    const document = list.documents.find((d) => d.id === doc);
    const wanted = kinds.find((k) => k.kind === (document ? document.kind : doc === "new" ? kind : undefined));
    page = wanted ? (
      <Editor
        key={doc + wanted.kind}
        id={id}
        kind={wanted}
        document={document}
        married={married}
        justSaved={saved !== undefined && saved === document?.id}
        onSaved={async (next) => {
          setSaved(next.id);
          await load();
        }}
        onEdit={() => setSaved(undefined)}
        reload={load}
      />
    ) : (
      <>
        <PageHeader title={t("doc.gone.title")} intro={t("doc.gone.body")} />
        <Button asChild variant="outline">
          <Link to={documentsPath(id)}>{t("doc.back_to_list")}</Link>
        </Button>
      </>
    );
  }
  return (
    <>
      {doc === undefined ? (
        <BackToReturn id={id} />
      ) : (
        <Link
          to={documentsPath(id)}
          className="mb-4 inline-flex items-center gap-1.5 py-1 text-small text-accent underline-offset-4 hover:underline"
        >
          <ArrowLeft aria-hidden="true" className="size-4" />
          {t("doc.back_to_list")}
        </Link>
      )}
      {page}
    </>
  );
}

function summaryOf(t: T, doc: TaxDocument): string | undefined {
  const box = MAIN_BOX[doc.kind];
  const amount = box !== undefined ? doc.boxes[box] : undefined;
  return typeof amount === "string" ? t("doc.main_amount", { box: box ?? "", amount: formatMoney(amount) }) : undefined;
}

function DocumentsList({
  id,
  list,
  kinds,
  onDeleted,
}: {
  id: string;
  list: DocumentList;
  kinds: DocumentKind[];
  onDeleted: () => Promise<void>;
}) {
  const { t } = useI18n();
  const [target, setTarget] = useState<TaxDocument>();
  const [, redraw] = useState(0);
  const checkup = useIsCheckup(id);
  const { documents, required } = list;
  const drafts = draftsIn(id);
  const begun = kinds.filter(({ kind }) => drafts.includes(newDraft(kind)));
  const title = (doc: TaxDocument) => titleOf(t, doc);
  return (
    <>
      <PageHeader
        title={t("nav.documents")}
        intro={t("doc.intro")}
        aside={
          documents.length > 0 && (
            <Button asChild>
              <Link to={documentsPath(id, "new")}>
                <Plus aria-hidden="true" />
                {t("doc.add")}
              </Link>
            </Button>
          )
        }
      />
      <div className="space-y-8">
        {begun.length > 0 && (
          <section>
            <h2 className="mb-3 text-heading font-semibold">{t("doc.begun")}</h2>
            <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
              {begun.map(({ kind }) => {
                const name = formName(t, kind);
                return (
                  <li key={kind} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3.5 sm:px-5">
                    <p className="min-w-0 flex-1 basis-60 font-medium">{t("doc.begun_one", { kind: name })}</p>
                    <div className="-mx-3 flex sm:mx-0">
                      <Button asChild variant="ghost" className="px-3">
                        <Link to={documentsPath(id, "new", kind)} aria-label={t("doc.begun_open_label", { kind: name })}>
                          {t("doc.begun_open")}
                        </Link>
                      </Button>
                      <Button
                        variant="danger-ghost"
                        className="px-3"
                        aria-label={t("doc.begun_discard_label", { kind: name })}
                        onClick={() => {
                          dropDraft(id, newDraft(kind));
                          redraw((n) => n + 1);
                          focusHeading();
                        }}
                      >
                        {t("doc.discard")}
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
        {documents.length === 0 ? (
          <Card className="px-6 py-10 text-center">
            <FileText aria-hidden="true" className="mx-auto mb-3 size-8 text-accent" />
            <CardTitle>{t("doc.empty.title")}</CardTitle>
            <p className="mx-auto mt-2 max-w-[30rem] text-small text-muted">{t("doc.empty.body")}</p>
            <Button asChild className="mt-5">
              <Link to={documentsPath(id, "new")}>
                <Plus aria-hidden="true" />
                {t("doc.add")}
              </Link>
            </Button>
          </Card>
        ) : (
          <section>
            <h2 className="mb-3 text-heading font-semibold">{t("doc.entered")}</h2>
            <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
              {documents.map((doc) => (
                <li key={doc.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3.5 sm:px-5">
                  <div className="min-w-0 flex-1 basis-60">
                    <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <Link
                        to={documentsPath(id, doc.id)}
                        className="font-medium break-words underline-offset-4 hover:text-accent hover:underline"
                      >
                        {title(doc)}
                      </Link>
                      {doc.owner !== "taxpayer" && <Badge>{t(`doc.owner.${doc.owner}`)}</Badge>}
                      {drafts.includes(doc.id) && <Badge>{t("doc.changes_unsaved")}</Badge>}
                    </p>
                    <p className="flex flex-wrap gap-x-3 text-fine text-muted">
                      <span>{kindName(t, doc.kind)}</span>
                      {summaryOf(t, doc) && <span className="tabular-nums">{summaryOf(t, doc)}</span>}
                    </p>
                    {(doc.missing.length > 0 || doc.checks.length > 0) && (
                      <p className="mt-1 flex items-center gap-1.5 text-fine">
                        <CircleAlert aria-hidden="true" className="size-4 shrink-0 text-accent" />
                        {[
                          doc.missing.length > 0 && t(doc.missing.length === 1 ? "doc.missing_one" : "doc.missing_count", { n: doc.missing.length }),
                          doc.checks.length > 0 && t(doc.checks.length === 1 ? "doc.check_one" : "doc.check_count", { n: doc.checks.length }),
                        ]
                          .filter(Boolean)
                          .join(t("list.separator"))}
                      </p>
                    )}
                  </div>
                  <div className="-mx-3 flex sm:mx-0">
                    <Button asChild variant="ghost" className="px-3">
                      <Link to={documentsPath(id, doc.id)} aria-label={t("doc.edit_label", { title: title(doc) })}>
                        {t("doc.edit")}
                      </Link>
                    </Button>
                    <Button
                      variant="danger-ghost"
                      className="px-3"
                      aria-haspopup="dialog"
                      aria-label={t("returns.delete_label", { title: title(doc) })}
                      onClick={() => setTarget(doc)}
                    >
                      {t("returns.delete")}
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
        <Checklist id={id} required={required} kinds={kinds} />
        {checkup && documents.length > 0 && (
          <p>
            <NextPart to={filedPath(id)} part="checkup.part.filed" />
          </p>
        )}
      </div>
      <DeleteDocumentDialog
        id={id}
        target={target && { doc: target.id, title: title(target) }}
        onClose={() => setTarget(undefined)}
        onDeleted={onDeleted}
      />
    </>
  );
}

/** What the engine still wants, from the answers so far. Identity papers are only to have at hand. */
function Checklist({ id, required, kinds }: { id: string; required: DocumentList["required"]; kinds: DocumentKind[] }) {
  const { t } = useI18n();
  const wanted = [...new Map(required.map((r) => [r.kind + r.status, r])).values()].filter((r) => r.status !== "not_applicable");
  return (
    <section>
      <h2 className="text-heading font-semibold">{t("doc.checklist")}</h2>
      <p className="mt-1 mb-3 max-w-[42rem] text-small text-muted">{t("doc.checklist.intro")}</p>
      {wanted.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-field px-5 py-5 text-small text-muted">{t("doc.checklist.empty")}</p>
      ) : (
        <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
          {wanted.map(({ kind, status }) => {
            const can = kinds.some((k) => k.kind === kind);
            const have = status === "have";
            const Icon = have ? CircleCheck : CircleDashed;
            const about = keyOr(`need.${kind}`, "need.other");
            return (
              <li key={kind + status} className="flex items-start gap-3 px-4 py-3.5 sm:px-5">
                <Icon aria-hidden="true" className={have ? "mt-0.5 size-5 shrink-0 text-accent" : "mt-0.5 size-5 shrink-0 text-muted"} />
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{can ? [...new Set([formName(t, kind), kindName(t, kind)])].join(" · ") : about === "need.other" ? kind : t(about)}</p>
                  <p className="text-fine text-muted">
                    {t(have ? "doc.need.have" : can ? "doc.need.enter" : "doc.need.at_hand")}
                  </p>
                </div>
                {!have && can && (
                  <Button asChild variant="outline" className="shrink-0">
                    <Link to={documentsPath(id, "new", kind)} aria-label={t("doc.enter_label", { kind: formName(t, kind) })}>
                      {t("doc.enter")}
                    </Link>
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function Picker({ id, kinds }: { id: string; kinds: DocumentKind[] }) {
  const { t } = useI18n();
  const item = (kind: DocumentKind, big: boolean) => (
    <li key={kind.kind}>
      <Link
        to={documentsPath(id, "new", kind.kind)}
        className={
          big
            ? "block h-full rounded-2xl border border-line bg-surface p-5 hover:border-accent hover:bg-accent-soft"
            : "flex min-h-12 flex-col justify-center gap-x-3 px-4 py-2.5 sm:flex-row sm:items-baseline sm:justify-start hover:bg-sunken sm:px-5"
        }
      >
        {formName(t, kind.kind) === kind.kind && (
          <span className={big ? "block text-heading font-semibold" : "w-28 shrink-0 font-medium"}>{kind.kind}</span>
        )}
        <span className={big ? "block font-medium" : "min-w-0 text-small"}>{kindName(t, kind.kind)}</span>
        {big && <span className="mt-1 block text-small text-muted">{t(keyOr(`kindname.${kind.kind}.who`, "kindname.other"))}</span>}
      </Link>
    </li>
  );
  return (
    <>
      <PageHeader title={t("doc.pick.title")} intro={t("doc.pick.intro")} />
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{kinds.slice(0, COMMON).map((kind) => item(kind, true))}</ul>
      <h2 className="mt-10 mb-3 text-heading font-semibold">{t("doc.pick.others")}</h2>
      <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
        {kinds.slice(COMMON).map((kind) => item(kind, false))}
      </ul>
      <p className="mt-4 text-small text-muted">{t("doc.pick.not_listed")}</p>
    </>
  );
}

const focusHeading = () => setTimeout(() => window.document.querySelector<HTMLElement>("main h1")?.focus());

function Editor({
  id,
  kind,
  document,
  married,
  justSaved,
  onSaved,
  onEdit,
  reload,
}: {
  id: string;
  kind: DocumentKind;
  document?: TaxDocument;
  married: boolean;
  justSaved: boolean;
  onSaved: (document: TaxDocument) => Promise<void>;
  onEdit: () => void;
  reload: () => Promise<void>;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const checkup = useIsCheckup(id);
  const slot = document?.id ?? newDraft(kind.kind);
  const canAskOwner = married && kind.owners.length > 1;
  const [draft, setDraft] = useState<FormDraft>(() => draftOf(id, slot) ?? draftFrom(kind, document, canAskOwner));
  const [restored, setRestored] = useState(() => draftOf(id, slot) !== undefined);
  const [conflict, setConflict] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const note = useRef<HTMLDivElement>(null);
  // A new document that has just been saved stays here until its own page opens. It is no draft any more.
  const [added, setAdded] = useState(false);
  const changed = !added && isChanged(kind, draft, draftFrom(kind, document, canAskOwner));

  useEffect(() => {
    if (changed) keepDraft(id, slot, draft);
    else dropDraft(id, slot);
  }, [changed, draft, id, slot]);
  useEffect(() => {
    if (justSaved) note.current?.focus();
  }, [justSaved]);

  const save = async (input: DocumentInput) => {
    let saved: TaxDocument;
    try {
      saved = document
        ? await api.saveDocument(id, document.id, document.revision, input)
        : await api.addDocument(id, kind.kind, input);
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "changed_elsewhere")) throw error;
      // Their version is read again, so the next save names it; what is typed here stays.
      await reload();
      setConflict(true);
      return;
    }
    dropDraft(id, slot);
    setConflict(false);
    setRestored(false);
    setDraft(draftFrom(kind, saved));
    if (!document) setAdded(true);
    announce(t("doc.saved"));
    await onSaved(saved);
    if (!document) navigate(documentsPath(id, saved.id), { replace: true });
  };
  const discard = () => {
    dropDraft(id, slot);
    setConflict(false);
    setRestored(false);
    setDraft(draftFrom(kind, document, canAskOwner));
    announce(t("doc.discarded"));
    focusHeading();
  };
  const odd = document ? document.checks.length + document.missing.length : 0;
  const source = safeUrl(kind.source_url);
  return (
    <>
      <PageHeader
        title={t(document ? "doc.edit_title" : "doc.new_title", { kind: formName(t, kind.kind) })}
        intro={formName(t, kind.kind) === kind.kind ? kindName(t, kind.kind) : undefined}
        aside={
          document && (
            <Button variant="danger-ghost" aria-haspopup="dialog" onClick={() => setDeleting(true)}>
              {t("returns.delete")}
            </Button>
          )
        }
      />
      <div className="-mt-3 space-y-5">
        {justSaved && !changed && (
          <div ref={note} tabIndex={-1} className="outline-none">
            <Alert>
              <p className="font-semibold">{t("doc.saved")}</p>
              <p>{t(odd === 0 ? "doc.saved.none" : "doc.saved.look")}</p>
              <p className="flex flex-wrap gap-x-6">
                <Link
                  to={documentsPath(id, "new")}
                  className="inline-flex min-h-11 items-center text-accent underline underline-offset-4 hover:text-accent-hover"
                >
                  {t("doc.add_another")}
                </Link>
                {checkup && <NextPart to={filedPath(id)} part="checkup.part.filed" />}
              </p>
            </Alert>
          </div>
        )}
        {restored && changed && !conflict && (
          <Alert>
            <p className="font-semibold">{t("doc.unsaved")}</p>
            <p>{t("doc.restored")}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button type="submit" form={FORM_ID}>
                {t("doc.save")}
              </Button>
              <Button variant="outline" onClick={discard}>
                {t("doc.discard")}
              </Button>
            </div>
          </Alert>
        )}
        {conflict && (
          <Alert tone="error" role="alert">
            <p className="font-semibold">{t("doc.conflict.title")}</p>
            <p>{t("doc.conflict.body")}</p>
            <OtherVersion kind={kind} draft={draft} other={draftFrom(kind, document)} />
            <Button variant="outline" className="mt-3" onClick={discard}>
              {t("interview.conflict.theirs")}
            </Button>
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-x-6">
          <More summary={t("doc.copy_help")}>
            <p>{t("doc.copy_help.body")}</p>
          </More>
          {source && (
            <a
              href={source}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex min-h-11 items-center gap-1 text-small text-accent underline-offset-4 hover:underline"
            >
              {t("doc.official")}
              <ExternalLink aria-hidden="true" className="size-3.5" />
              <span className="sr-only"> {t("common.new_tab")}</span>
            </a>
          )}
        </div>
        <DocumentForm
          kind={kind}
          document={document}
          married={married}
          draft={draft}
          onDraft={(next) => {
            onEdit();
            setDraft(next);
          }}
          unsaved={changed}
          onSave={save}
          onDiscard={discard}
          onLeave={() => navigate(documentsPath(id))}
        />
      </div>
      <DeleteDocumentDialog
        id={id}
        target={deleting && document ? { doc: document.id, title: titleOf(t, document) } : undefined}
        onClose={() => setDeleting(false)}
        onDeleted={async () => {
          dropDraft(id, slot);
          await reload();
          navigate(documentsPath(id), { replace: true });
        }}
      />
    </>
  );
}

function DeleteDocumentDialog({
  id,
  target,
  onClose,
  onDeleted,
}: {
  id: string;
  target: { doc: string; title: string } | undefined;
  onClose: () => void;
  onDeleted: () => Promise<void>;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => setError(undefined), [target?.doc]);
  const remove = async () => {
    if (!target) return;
    setBusy(true);
    setError(undefined);
    try {
      await api.deleteDocument(id, target.doc).catch((caught: unknown) => {
        // Already deleted in another window: what was asked for is so.
        if (!(caught instanceof ApiError && caught.code === "not_found")) throw caught;
      });
      onClose();
      await onDeleted();
      announce(t("returns.deleted", { title: target.title }));
      focusHeading();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={target !== undefined} onClose={() => !busy && onClose()} title={target && t("delete.title", { title: target.title })}>
      <div className="space-y-4">
        <p>{t("doc.delete.body")}</p>
        {error !== undefined && <ErrorNote error={error} />}
        <div className="flex flex-wrap justify-end gap-3 pt-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" onClick={() => void remove()} disabled={busy}>
            {busy ? t("delete.busy") : t("doc.delete.confirm")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Damaged({ id, doc, onDone }: { id: string; doc: string; onDone: () => Promise<void> }) {
  const { t } = useI18n();
  const [asking, setAsking] = useState(false);
  return (
    <Alert tone="error" role="alert">
      <p className="font-semibold">{t("doc.damaged.title")}</p>
      <p>{t("doc.damaged.body")}</p>
      <Button variant="danger-ghost" className="-ml-4 mt-2" aria-haspopup="dialog" onClick={() => setAsking(true)}>
        {t("doc.damaged.delete")}
      </Button>
      <DeleteDocumentDialog
        id={id}
        target={asking ? { doc, title: t("doc.damaged.name") } : undefined}
        onClose={() => setAsking(false)}
        onDeleted={async () => {
          await onDone();
        }}
      />
    </Alert>
  );
}

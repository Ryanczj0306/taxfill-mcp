import { CircleAlert, CircleCheck, CircleDashed, ExternalLink, FileText, Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApp, useIsEstimate } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader, UpLink, useAfterDraw, useWay, WayLink } from "@/components/common";
import { DocumentForm, draftFrom, isChanged, OtherVersion } from "@/components/documents/document-form";
import { More } from "@/components/fields";
import { useNextPart } from "@/components/next-part";
import { useIsCheckup, useIsPrepared } from "@/components/only-checkup";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { keyOr, useI18n } from "@/i18n";
import { api, ApiError, type DocumentInput, type DocumentKind, type DocumentList, type TaxDocument } from "@/lib/api";
import { today, w2Day } from "@/lib/days";
import { draftOf, draftsIn, dropDraft, keepDraft, newDraft, type FormDraft } from "@/lib/document-drafts";
import { formatDate, formatMoney, safeUrl } from "@/lib/format";
import { printMoney } from "@/lib/money";
import { hasStudent, isMarried, isWithoutWork } from "@/lib/interview";
import { checklist, INTEREST_ABROAD, isAbroad, kindForYear, type Expected } from "@/lib/paper";
import { documentsPath, filedPath, questionsPath, Link, navigate, withBack, type Back } from "@/lib/router";
import { saysNoPay } from "@/lib/return-questions";
import { sentences } from "@/lib/text";
import { BackToReturn } from "@/pages/interview";

/** The five kinds most people get; the server lists them first. */
const COMMON = 5;
const MAIN_BOX: Record<string, string> = { "W-2": "1", "1042-S": "2", "1099-INT": "1", "1099-DIV": "1a", "1099-B": "1d" };

type T = ReturnType<typeof useI18n>["t"];
const kindName = (t: T, kind: string) => t(keyOr(`kindname.${kind}`, "kindname.other"));
/** A form goes by its number, a pay stub by its name. */
const formName = (t: T, kind: string) => (/\d/.test(kind) ? kind : kindName(t, kind));
/** The Form W-2 is still to come. In the year of an estimate a pay stub stands in for it. */
const w2Comes = (year: number | undefined): year is number => year !== undefined && today() <= w2Day(year);
/** When the W-2 comes: for a past year the person already has it. */
const w2Text = ({ t, locale }: Pick<ReturnType<typeof useI18n>, "t" | "locale">, year: number, stub: boolean) =>
  w2Comes(year)
    ? t(stub ? "doc.need.w2_stub" : "doc.need.w2_coming", { year, date: formatDate(w2Day(year), locale) })
    : t("doc.need.w2", { year, date: formatDate(w2Day(year), locale) });
const titleOf = (t: T, { kind, payer }: Pick<TaxDocument, "kind" | "payer">) =>
  payer ? t("doc.title", { kind: formName(t, kind), payer }) : formName(t, kind);

/** The pages of the documents, each with the way back to where the person came from. */
const useTo = (id: string, back?: Back) => (doc?: string, kind?: string) => withBack(documentsPath(id, doc, kind), back);

type Loaded = { list?: DocumentList; kinds?: DocumentKind[]; married: boolean; expected: Expected; year?: number; error?: unknown };

/** `prepared`: the calculator asks whether there was a Form W-2 or a job, and a "no" takes the W-2 off the list. */
function useDocuments(id: string, prepared: boolean) {
  const [state, setState] = useState<Loaded>({ married: false, expected: {} });
  const load = useCallback(async () => {
    try {
      const [list, kinds, interview, noPay] = await Promise.all([
        api.documents(id),
        api.documentKinds(),
        // For whose document it is and how that year's paper numbers its boxes: the page works without it.
        api.interview(id).catch(() => undefined),
        prepared && api.returnQuestions(id).then(saysNoPay, () => false),
      ]);
      const used = (kind: string) =>
        new Set(list.documents.flatMap((d) => (d.kind === kind ? Object.keys(d.boxes) : [])));
      setState({
        list,
        kinds: interview ? kinds.map((k) => kindForYear(k, interview.year, used(k.kind))) : kinds,
        married: interview !== undefined && isMarried(interview),
        expected: interview ? { student: hasStudent(interview), idle: isWithoutWork(interview) || noPay, noPay } : {},
        year: interview?.year,
      });
    } catch (error) {
      setState((before) => ({ ...before, error }));
    }
  }, [id, prepared]);
  useEffect(() => void load(), [load]);
  const add = (document: TaxDocument) =>
    setState((before) => before.list ? { ...before, list: { ...before.list, documents: [...before.list.documents, document] } } : before);
  return { ...state, load, add };
}

export function DocumentsPage({ id, doc, kind, back }: { id: string; doc?: string; kind?: string; back?: Back }) {
  const { t } = useI18n();
  const { list, kinds, married, expected, year, error, load, add } = useDocuments(id, useIsPrepared(id));
  const estimate = useIsEstimate(id);
  const to = useTo(id, back);
  // Every address has a form of its own. Only a new document keeps the one it has when the first save moves it to its own
  // address: somebody may be typing in it.
  const [made, setMade] = useState<string>();
  const [form, setForm] = useState({ doc, count: 0 });
  if (form.doc !== doc) setForm({ doc, count: form.count + (form.doc === "new" && doc === made ? 0 : 1) });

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
  else if (doc === undefined) page = <DocumentsList id={id} list={list} kinds={kinds} expected={expected} year={year} onDeleted={load} back={back} />;
  else if (doc === "new" && kind === undefined) page = <Picker to={to} kinds={kinds} stubs={estimate && w2Comes(year) && !expected.idle} />;
  else {
    const document = list.documents.find((d) => d.id === doc);
    const wanted = kinds.find((k) => k.kind === (document ? document.kind : doc === "new" ? kind : undefined));
    page = wanted ? (
      <Editor
        key={form.count + wanted.kind}
        id={id}
        kind={wanted}
        loaded={document}
        notCovered={document !== undefined && list.not_covered.includes(document.id)}
        married={married}
        year={year}
        onMade={(document) => {
          add(document);
          setMade(document.id);
        }}
        reload={load}
        back={back}
      />
    ) : (
      <>
        <PageHeader title={t("doc.gone.title")} intro={t("doc.gone.body")} />
        <Button asChild variant="outline">
          <Link to={to()}>{t("doc.back_to_list")}</Link>
        </Button>
      </>
    );
  }
  return (
    <>
      {doc === undefined ? (
        <BackToReturn id={id} back={back} />
      ) : (
        <UpLink id={id} back={back} to={documentsPath(id)}>
          {t("doc.back_to_list")}
        </UpLink>
      )}
      {page}
    </>
  );
}

function summaryOf(t: T, doc: TaxDocument): string | undefined {
  if (doc.kind === "paystub" && typeof doc.boxes.gross_ytd === "string")
    return t("answer.pair", { name: t("paystub.ytd", { name: t("paystub.gross") }), value: formatMoney(doc.boxes.gross_ytd) });
  const abroad = isAbroad(doc.kind) ? (doc.boxes.interest ?? doc.boxes.interest_at_end) : undefined;
  if (typeof abroad === "string") return t("doc.main_interest", { amount: printMoney(abroad), currency: String(doc.boxes.currency ?? "") }).trim();
  const box = MAIN_BOX[doc.kind];
  const amount = box !== undefined ? doc.boxes[box] : undefined;
  return typeof amount === "string" ? t("doc.main_amount", { box: box ?? "", amount: formatMoney(amount) }) : undefined;
}

function DocumentsList({
  id,
  list,
  kinds,
  expected,
  year,
  onDeleted,
  back,
}: {
  id: string;
  list: DocumentList;
  kinds: DocumentKind[];
  expected: Expected;
  year?: number;
  onDeleted: () => Promise<void>;
  back?: Back;
}) {
  const { t, locale } = useI18n();
  const to = useTo(id, back);
  const way = useWay(id, back);
  const next = useNextPart(id, "documents");
  const estimate = useIsEstimate(id);
  const stubs = estimate && w2Comes(year) && !expected.idle;
  const [target, setTarget] = useState<TaxDocument>();
  const [, redraw] = useState(0);
  const prepared = useIsPrepared(id);
  const { documents } = list;
  const drafts = draftsIn(id);
  const begun = kinds.filter(({ kind }) => drafts.includes(newDraft(kind)));
  const title = (doc: TaxDocument) => titleOf(t, doc);
  return (
    <>
      <PageHeader
        title={t("nav.documents")}
        intro={t(stubs ? "doc.intro.estimate" : "doc.intro")}
        aside={
          documents.length > 0 && (
            <Button asChild>
              <Link to={to("new")}>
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
                        <Link to={to("new", kind)} aria-label={t("doc.begun_open_label", { kind: name })}>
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
            <p className="mx-auto mt-2 max-w-[30rem] text-small text-muted">
              {stubs
                ? t("doc.empty.stub", { year, date: formatDate(w2Day(year), locale) })
                : expected.idle
                  ? t("doc.empty.idle")
                  : sentences([t("doc.empty.body"), ...(year !== undefined ? [w2Text({ t, locale }, year, false)] : [])])}
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-3">
              {stubs && (
                <Button asChild>
                  <Link to={to("new", "paystub")}>{t("doc.enter_stub")}</Link>
                </Button>
              )}
              <Button asChild variant={stubs ? "outline" : "primary"}>
                <Link to={to("new")}>
                  <Plus aria-hidden="true" />
                  {t("doc.add")}
                </Link>
              </Button>
              {prepared && !expected.noPay && (
                <Button asChild variant="ghost">
                  <Link to={questionsPath(id)}>{t("return.next.documents.none")}</Link>
                </Button>
              )}
            </div>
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
                        to={to(doc.id)}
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
                    {list.replaced.includes(doc.id) && <p className="text-fine">{t("doc.replaced")}</p>}
                    {list.not_covered.includes(doc.id) && <p className="text-fine">{t("doc.not_covered")}</p>}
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
                      <Link to={to(doc.id)} aria-label={t("doc.edit_label", { title: title(doc) })}>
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
        <Checklist to={to} list={list} kinds={kinds} expected={expected} year={year} stubs={stubs} />
        {(prepared || back || next) && documents.length > 0 && (
          <p>
            <WayLink way={prepared ? way(questionsPath(id), "checkup.part.questions") : way(next?.to ?? filedPath(id), next?.part ?? "checkup.part.filed")} />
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
function Checklist({
  to,
  list,
  kinds,
  expected,
  year,
  stubs,
}: {
  to: ReturnType<typeof useTo>;
  list: DocumentList;
  kinds: DocumentKind[];
  expected: Expected;
  year?: number;
  /** A pay stub can stand in for the Form W-2 for now. */
  stubs: boolean;
}) {
  const { t, locale } = useI18n();
  const entered = list.documents.some(({ kind }) => kind === "paystub");
  const when = (kind: string, can: boolean) =>
    kind === "W-2" && year !== undefined ? w2Text({ t, locale }, year, stubs && entered) : t(kind === "1042-S" ? "doc.need.1042s" : can ? "doc.need.enter" : "doc.need.at_hand");
  return (
    <section>
      <h2 className="text-heading font-semibold">{t("doc.checklist")}</h2>
      <p className="mt-1 mb-3 max-w-[42rem] text-small text-muted">{t("doc.checklist.intro")}</p>
      <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {checklist(list, expected).map(({ kind, status }) => {
          const can = kinds.some((k) => k.kind === kind);
          const have = status === "have";
          const Icon = have ? CircleCheck : CircleDashed;
          const about = keyOr(`need.${kind}`, "need.other");
          return (
            <li key={kind + status} className="flex items-start gap-3 px-4 py-3.5 sm:px-5">
              <Icon aria-hidden="true" className={have ? "mt-0.5 size-5 shrink-0 text-accent" : "mt-0.5 size-5 shrink-0 text-muted"} />
              <div className="flex min-w-0 flex-1 flex-wrap items-start gap-x-4 gap-y-3">
                <div className="min-w-0 flex-1 basis-48">
                  <p className="font-medium">{can ? [...new Set([formName(t, kind), kindName(t, kind)])].join(" · ") : about === "need.other" ? kind : t(about)}</p>
                  <p className="text-fine text-muted">
                    {have ? t("doc.need.have") : when(kind, can)}
                  </p>
                </div>
                {!have && !can && kind === "foreign account statement" && kinds.some((k) => k.kind === INTEREST_ABROAD) && (
                  <Button asChild variant="outline">
                    <Link to={to("new", INTEREST_ABROAD)} aria-label={t("doc.enter_label", { kind: kindName(t, INTEREST_ABROAD) })}>
                      {t("doc.enter")}
                    </Link>
                  </Button>
                )}
                {!have && can && (
                  <div className="flex shrink-0 flex-wrap gap-2">
                    {kind === "W-2" && stubs && !entered && (
                      <Button asChild variant="outline">
                        <Link to={to("new", "paystub")}>{t("doc.enter_stub")}</Link>
                      </Button>
                    )}
                    <Button asChild variant={kind === "W-2" && stubs && !entered ? "ghost" : "outline"}>
                      <Link to={to("new", kind)} aria-label={t("doc.enter_label", { kind: formName(t, kind) })}>
                        {t("doc.enter")}
                      </Link>
                    </Button>
                  </div>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Picker({ to, kinds, stubs }: { to: ReturnType<typeof useTo>; kinds: DocumentKind[]; stubs: boolean }) {
  const { t } = useI18n();
  const first = [...kinds.filter(({ kind }) => stubs && kind === "paystub"), ...kinds.slice(0, COMMON)];
  const item = (kind: DocumentKind, big: boolean) => (
    <li key={kind.kind}>
      <Link
        to={to("new", kind.kind)}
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
        {!kind.covered && <span className="text-fine text-muted sm:ml-auto">{t("doc.pick.not_covered")}</span>}
        {big && <span className="mt-1 block text-small text-muted">{t(keyOr(`kindname.${kind.kind}.who`, "kindname.other"))}</span>}
      </Link>
    </li>
  );
  return (
    <>
      <PageHeader title={t("doc.pick.title")} intro={t("doc.pick.intro")} />
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{first.map((kind) => item(kind, true))}</ul>
      <h2 className="mt-10 mb-3 text-heading font-semibold">{t("doc.pick.others")}</h2>
      <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
        {kinds.filter((kind) => !first.includes(kind)).map((kind) => item(kind, false))}
      </ul>
      <p className="mt-4 text-small text-muted">{t("doc.pick.not_listed")}</p>
    </>
  );
}

const focusHeading = () => setTimeout(() => window.document.querySelector<HTMLElement>("main h1")?.focus());

function Editor({
  id,
  kind,
  loaded,
  notCovered,
  married,
  year,
  onMade,
  reload,
  back,
}: {
  id: string;
  kind: DocumentKind;
  /** As the list has it; undefined for a new one. */
  loaded?: TaxDocument;
  /** No return is worked out with it. Of a kind that is covered: with a scholarship that no treaty exempts. */
  notCovered: boolean;
  married: boolean;
  year?: number;
  /** The list has it from then on, and its own address shows it. */
  onMade: (document: TaxDocument) => void;
  reload: () => Promise<void>;
  back?: Back;
}) {
  const { t } = useI18n();
  const { announce } = useApp();
  const checkup = useIsCheckup(id);
  const to = useTo(id, back);
  const way = useWay(id, back);
  const next = useNextPart(id, "documents");
  const after = useAfterDraw();
  // What was saved here last, until the list has it too.
  const [mine, setMine] = useState<TaxDocument>();
  useEffect(() => setMine(undefined), [loaded]);
  const document = mine ?? loaded;
  const [turn, setTurn] = useState(0);
  const slot = document?.id ?? newDraft(kind.kind);
  const canAskOwner = married && kind.owners.length > 1;
  const [draft, setDraft] = useState<FormDraft>(() => draftOf(id, slot) ?? draftFrom(kind, document, canAskOwner));
  const [restored, setRestored] = useState(() => draftOf(id, slot) !== undefined);
  const [conflict, setConflict] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const other = useRef<HTMLDivElement>(null);
  const changed = isChanged(kind, draft, draftFrom(kind, document, canAskOwner));

  useEffect(() => {
    if (changed) keepDraft(id, slot, draft);
    else dropDraft(id, slot);
  }, [changed, draft, id, slot]);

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
      return after(() => other.current?.focus());
    }
    dropDraft(id, slot);
    setConflict(false);
    setRestored(false);
    setMine(saved);
    const fresh = draftFrom(kind, saved);
    // What was typed while the answer was on its way stays, and is not saved yet.
    setDraft((now) => (now === draft ? fresh : now));
    setTurn(turn + 1);
    // Together with "saved", not after the list is read again: that would call back whoever has gone on by then.
    if (!document) {
      onMade(saved);
      navigate(to(saved.id), { replace: true, stay: true });
    }
    await reload();
  };
  const discard = () => {
    dropDraft(id, slot);
    setConflict(false);
    setRestored(false);
    setDraft(draftFrom(kind, document, canAskOwner));
    announce(t("doc.discarded"));
    after(() => window.document.querySelector<HTMLElement>("main h1")?.focus());
  };
  const odd = document ? document.checks.length + document.missing.length : 0;
  const stub = kind.kind === "paystub";
  // A paper without a number of its own has no page there.
  const source = /\d/.test(kind.kind) ? safeUrl(kind.source_url) : undefined;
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
        {restored && changed && !conflict && (
          <Alert>
            <p className="font-semibold">{t("doc.unsaved")}</p>
            <p>{t("doc.restored")}</p>
          </Alert>
        )}
        {conflict && (
          <div ref={other} tabIndex={-1} className="outline-none">
            <Alert tone="error" role="alert">
              <p className="font-semibold">{t("doc.conflict.title")}</p>
              <p>{t("doc.conflict.body")}</p>
              <OtherVersion kind={kind} draft={draft} other={draftFrom(kind, document)} />
              <Button variant="outline" className="mt-3" onClick={discard}>
                {t("interview.conflict.theirs")}
              </Button>
            </Alert>
          </div>
        )}
        {!kind.covered && <Alert>{t("doc.not_covered")}</Alert>}
        <div className="flex flex-wrap items-center gap-x-6">
          <More summary={t(stub ? "doc.copy_help.paystub" : "doc.copy_help")}>
            <p>{t(stub ? "doc.copy_help.paystub.body" : "doc.copy_help.body")}</p>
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
          year={year}
          draft={draft}
          onDraft={setDraft}
          unsaved={changed}
          onSave={save}
          onDiscard={discard}
          turn={turn}
          saved={
            document && {
              text: t("doc.saved"),
              way: checkup || back ? way(next?.to ?? filedPath(id), next?.part ?? "checkup.part.filed") : { to: documentsPath(id), text: t("doc.back_to_list") },
              more: (
                <Button asChild variant="outline">
                  <Link to={to("new")}>{t("doc.add_another")}</Link>
                </Button>
              ),
            }
          }
        >
          {turn > 0 && !changed && <p>{t(kind.covered && notCovered ? "problem.taxable_scholarship_not_covered" : odd > 0 ? "doc.saved.look" : stub ? "doc.saved.paystub" : "doc.saved.none")}</p>}
        </DocumentForm>
      </div>
      <DeleteDocumentDialog
        id={id}
        target={deleting && document ? { doc: document.id, title: titleOf(t, document) } : undefined}
        onClose={() => setDeleting(false)}
        onDeleted={async () => {
          dropDraft(id, slot);
          navigate(to(), { replace: true });
          await reload();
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

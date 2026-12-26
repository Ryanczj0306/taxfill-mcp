import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useIsEstimate } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader, UpLink, useAfterDraw } from "@/components/common";
import { NoFigures } from "@/components/calculation/no-figures";
import { goTo, GoLink, SaidList, Section } from "@/components/checkup/parts";
import { makeWords, type Said, type Words } from "@/components/checkup/words";
import { BlankForms, blanksIn } from "@/components/export/blanks";
import { detailId, Details, detailWhose, inPageOrder } from "@/components/export/details";
import { Done, save, type Made } from "@/components/export/done";
import { Hand, handKey } from "@/components/export/hand";
import { LeaveGuard } from "@/components/export/leave";
import { OldFile } from "@/components/export/old-file";
import { openLink, tooEarly } from "@/components/export/open";
import { tell as tellSteps } from "@/components/export/told";
import { gaps, toPersonal, whyWrong, type Typed, type Where } from "@/components/export/typed";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n, type MessageKey } from "@/i18n";
import { ApiError } from "@/lib/api";
import { formsApi, isFiling, wrongDetails, type FormsView, type Goal } from "@/lib/forms";
import { useInterview } from "@/lib/interview-store";
import { amendPath, backTo, exportPath, formsPath, stepsPath } from "@/lib/router";

/** What is still open, the personal details, and the file. The details are typed here, go into one request and are gone with
 *  this page. */
export function ExportPage({ id, goal }: { id: string; goal?: Goal }) {
  const { t, locale } = useI18n();
  const { interview } = useInterview(id);
  const [view, setView] = useState<FormsView>();
  const [error, setError] = useState<unknown>();
  const load = useCallback(async () => {
    setError(undefined);
    try {
      setView(await formsApi.forms(id, goal));
    } catch (caught) {
      setError(caught);
    }
  }, [id, goal]);
  useEffect(() => void load(), [load]);
  const words = useMemo(
    () =>
      makeWords(t, locale, {
        id, year: view?.year ?? 0, interview, back: backTo("export", goal),
        documents: (view?.documents ?? []).map((d) => ({ ...d, payer: d.payer ?? "" })),
      }),
    // t changes with the language alone
    [view, locale, id, interview, goal],
  );
  const estimate = useIsEstimate(id);
  const blanks = blanksIn(error);
  const intro = view?.goal === "compare" ? "export.intro.compare" : view?.goal === "estimate" ? "export.intro.estimate" : "export.intro";
  const other = view?.goals.find((one) => one !== view.goal);
  return (
    <>
      <UpLink id={id} to={formsPath(id, undefined, goal)}>
        {t("nav.forms")}
      </UpLink>
      <PageHeader title={t(estimate ? "nav.export.estimate" : "nav.export")} intro={view && view.sheets.length > 0 ? t(intro, { year: view.year }) : undefined} />
      {blanks && !view ? (
        <BlankForms forms={blanks} form={words.form} onDone={() => void load()} />
      ) : error !== undefined && !view ? (
        <ErrorNote error={error} title={t("export.load_failed")} onRetry={() => void load()} />
      ) : !view ? (
        <div className="space-y-6">
          <LoadingText />
          <Skeleton className="h-40 rounded-2xl" />
          <Skeleton className="h-72 rounded-2xl" />
        </div>
      ) : (
        <div className="space-y-10">
          {(other === "amend" || other === "compare") && <GoLink go={{ to: other === "compare" ? amendPath(id) : exportPath(id, other), text: t(`export.other.${other}`) }} />}
          {view.sheets.length === 0 ? (
            <>
              <OldFile words={words} exported={view.exported} goal={view.goal} stuck />
              <NoFigures words={words} problems={view.problems} form8843={view.form_8843} />
            </>
          ) : (
            <Make words={words} view={view} setView={setView} />
          )}
        </div>
      )}
    </>
  );
}

function Make({ words, view, setView }: { words: Words; view: FormsView; setView: (view: FormsView) => void }) {
  const { t, id } = words;
  const [typed, setTyped] = useState<Typed>({});
  const [where, setWhere] = useState<Where>("us");
  const [will, setWill] = useState<ReadonlySet<string>>(() => new Set(acknowledged(view)));
  const [wrong, setWrong] = useState<Record<string, MessageKey>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [changed, setChanged] = useState(false);
  const [made, setMade] = useState<Made>();
  const after = useAfterDraw();
  const answer = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const work = useRef<AbortController>(undefined);
  useEffect(() => () => work.current?.abort(), []);

  const filing = isFiling(view.goal);
  const entries = view.by_hand;
  const handOpen = entries.some((entry) => entry.needed && !will.has(handKey(entry)));
  const reasons = view.stamp.filter((reason) => reason !== "by_hand_open");
  const draft = reasons.length > 0 || handOpen;
  const anything = Object.values(typed).some((value) => value.trim() !== "");
  const wrongs = Object.keys(wrong);

  const type = (changes: Record<string, string>) => {
    setTyped((before) => ({ ...before, ...changes }));
    setWrong((before) => Object.fromEntries(Object.entries(before).filter(([name]) => !(name in changes) && !(name.startsWith("bank.") && Object.keys(changes)[0]?.startsWith("bank.")))));
  };
  const tell = () => after(() => answer.current?.focus());
  const refuse = (found: Record<string, MessageKey>) => {
    setWrong(found);
    tell();
  };
  const make = async () => {
    if (busy) return;
    setError(undefined);
    setChanged(false);
    const missing = filing ? gaps(typed, where) : {};
    if (Object.keys(missing).length > 0) return refuse(missing);
    setWrong({});
    setBusy(true);
    const { signal } = (work.current = new AbortController());
    try {
      const said = view.by_hand.filter((entry) => will.has(handKey(entry)));
      const file = await formsApi.exportFile(id, view, filing ? toPersonal(typed, where) : {}, said, signal);
      if (signal.aborted) return;
      const next = { ...file, url: URL.createObjectURL(file.file), view, typed, where };
      setMade(next);
      tellSteps(id, typed, where, view.personal.includes("bank.account"));
      // The server has noted the time; this one stands here until the page is opened again.
      const exported = file.stamp.length === 0 ? { at: new Date().toISOString(), outdated: false } : view.exported;
      setView({ ...view, exported, revision: file.revision, by_hand: view.by_hand.map((entry) => ({ ...entry, acknowledged: said.includes(entry) })) });
      save(next);
      after(() => {
        heading.current?.scrollIntoView({ block: "start" });
        heading.current?.focus({ preventScroll: true });
      });
    } catch (caught) {
      if (signal.aborted) return;
      const names = caught instanceof ApiError ? wrongDetails(caught.code, caught.params).filter((name) => view.personal.includes(name)) : [];
      if (caught instanceof ApiError && names.length > 0) return refuse(Object.fromEntries(names.map((name) => [name, whyWrong(caught.code, name)])));
      if (caught instanceof ApiError && caught.code === "changed_elsewhere") {
        try {
          const now = await formsApi.forms(id, view.goal, signal);
          setView(now);
          // What is asked in the same words stays ticked. The rest is new to the person.
          setWill((before) => new Set([...now.by_hand.map(handKey).filter((key) => before.has(key)), ...acknowledged(now)]));
          setChanged(true);
        } catch (again) {
          if (!signal.aborted) setError(again);
        }
      } else setError(caught);
      tell();
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  };
  const blanks = blanksIn(error);
  const stale = made !== undefined && (made.typed !== typed || made.where !== where);
  const listed = [...inPageOrder(view.personal).filter((name) => name in wrong), ...wrongs.filter((name) => !view.personal.includes(name))];
  const [first] = listed;

  return (
    <>
      <LeaveGuard active={anything && (made === undefined || stale)} />
      <OldFile words={words} exported={view.exported} goal={view.goal} />
      {filing && (
        <Section id="export-open" title={t("export.open.title")}>
          <Open words={words} view={view} handOpen={handOpen} />
        </Section>
      )}
      {filing && entries.length > 0 && (
        <Section id="export-hand" title={t("export.hand.title")}>
          <p className="max-w-[42rem]">{t("export.hand.body")}</p>
          <Hand
            words={words}
            view={view}
            done={will}
            onDone={(entry, yes) =>
              setWill((before) => {
                const next = new Set(before);
                if (yes) next.add(handKey(entry));
                else next.delete(handKey(entry));
                return next;
              })
            }
          />
        </Section>
      )}
      {filing ? (
        <Section id="export-details" title={t("export.details.title")}>
          <p className="max-w-[42rem]">{t("export.details.body")}</p>
          <Details view={view} typed={typed} onType={type} where={where} onWhere={setWhere} wrong={wrong} />
        </Section>
      ) : (
        <p>{t("export.details.none")}</p>
      )}
      <Section id="export-make" title={t("export.make.title")}>
        <div ref={answer} tabIndex={-1} className="space-y-3 outline-none empty:hidden">
          {wrongs.length > 0 && (
            <Alert tone="error" role="alert">
              <p className="font-semibold">{wrongs.length === 1 ? t("export.wrong.title_one") : t("export.wrong.title", { count: wrongs.length })}</p>
              <p>{t("export.wrong.body", { fields: words.several(listed.map((name) => detailWhose(t, view.names, name))) })}</p>
              <Button variant="outline" className="mt-3" onClick={() => first && goTo(detailId(first))}>
                {t("export.wrong.go")}
              </Button>
            </Alert>
          )}
          {changed && (
            <Alert role="alert">
              <p>{t("export.make.changed")}</p>
            </Alert>
          )}
          {error !== undefined &&
            (blanks ? (
              <BlankForms
                forms={blanks}
                form={words.form}
                onDone={() => {
                  setError(undefined);
                  void make();
                }}
              />
            ) : (
              <ErrorNote error={error} title={t("export.make.failed")} />
            ))}
        </div>
        {filing && (
          <div className="max-w-[42rem] space-y-1 text-small text-muted">
            <p>{t(draft ? "export.make.draft_hint" : "export.make.final_hint")}</p>
            {handOpen && reasons.length === 0 && <p>{t("export.make.draft_hand")}</p>}
          </div>
        )}
        {/* It keeps the focus while it works, so it is not disabled. */}
        <Button aria-disabled={busy} className={made && !stale ? undefined : "max-sm:w-full"} variant={made && !stale ? "outline" : "primary"} onClick={() => void make()}>
          {t(view.goal === "compare" ? "export.make.compare" : view.goal === "estimate" ? "export.make.estimate" : draft ? "export.make.draft" : "export.make.final")}
        </Button>
        <p role="status" className="text-small text-muted empty:hidden">
          {busy && t("export.make.busy")}
        </p>
      </Section>
      {made ? (
        <Done words={words} made={made} stale={stale} heading={heading} />
      ) : (
        filing && reasons.length === 0 && <GoLink go={{ to: stepsPath(id, view.goal), text: t("export.done.steps") }} />
      )}
    </>
  );
}

const acknowledged = (view: FormsView) => view.by_hand.filter((entry) => entry.acknowledged).map(handKey);

/** What is not finished, each with the page that finishes it. */
function Open({ words, view, handOpen }: { words: Words; view: FormsView; handOpen: boolean }) {
  const { t } = words;
  const { progress, questions_open, stamp } = view;
  const [forms, questions] = [openLink(words, view.goal, "not_checked"), openLink(words, view.goal, "question_open")];
  const count = (n: number, one: MessageKey, many: MessageKey) => t(n === 1 ? one : many, { count: n, items: progress.items });
  const left = progress.items - progress.checked - progress.changed - progress.failed;
  const open: Said[] = [
    ...(stamp.includes("check_failed") || progress.failed > 0 ? [{ text: t("export.open.failed"), go: forms }] : []),
    ...(progress.changed > 0 ? [{ text: count(progress.changed, "export.open.changed_one", "export.open.changed"), go: forms }] : []),
    ...(left > 0 ? [{ text: count(left, "export.open.left_one", "export.open.left"), go: forms }] : []),
    ...(questions_open > 0 ? [{ text: count(questions_open, "export.open.questions_one", "export.open.questions"), go: questions }] : []),
  ];
  // Something is open that the counts do not name.
  const early = stamp.includes("too_early") ? [{ text: t("stamp.too_early"), go: tooEarly(words, view.goal) }] : [];
  if (open.length === 0) open.push(...stamp.filter((reason) => reason !== "by_hand_open" && reason !== "too_early").map((reason) => ({ text: t(`stamp.${reason}`), go: forms })));
  open.push(...early);
  const unchecked = view.not_checked.length > 0 ? [{ text: t("export.open.not_checked"), go: forms }] : [];
  const notes = view.notes.map(words.packetNote);
  return (
    <>
      {open.length > 0 ? (
        <>
          <SaidList items={[...open, ...unchecked]} />
          <p>{t("export.open.some")}</p>
        </>
      ) : (
        <>
          <p className="max-w-[42rem] text-lead">{t(handOpen ? "export.open.only_hand" : "export.open.none")}</p>
          {unchecked.length > 0 && <SaidList items={unchecked} />}
        </>
      )}
      {notes.length > 0 && (
        <div>
          <h3 className="mb-2 font-semibold">{t("export.notes")}</h3>
          <SaidList items={[...new Set(notes)].map((text) => ({ text }))} />
        </div>
      )}
    </>
  );
}

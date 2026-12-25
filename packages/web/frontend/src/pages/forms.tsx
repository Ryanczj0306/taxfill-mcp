import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ErrorNote, PageHeader, useAfterDraw } from "@/components/common";
import { makeWords } from "@/components/checkup/words";
import { BlankForms, blanksIn } from "@/components/export/blanks";
import { makeFacts, type Known } from "@/components/forms/facts";
import { find, leftAt, nextLeft, stopsOf, type Stop } from "@/components/forms/order";
import { Overview } from "@/components/forms/overview";
import { Reader } from "@/components/forms/reader";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/i18n";
import { api, ApiError } from "@/lib/api";
import { formsApi, type Cell, type FormsView, type Goal, type Item } from "@/lib/forms";
import { useInterview } from "@/lib/interview-store";
import { afterSaving } from "@/lib/return-questions";
import { backTo, formsPath, navigate } from "@/lib/router";
import { BackToReturn } from "@/pages/interview";

/** Where the person was when they left to correct something, and what stood there: the way back leads to the page alone.
 *  In memory only, because it can be an amount. */
const left = new Map<string, { at: string; goal: Goal; cell?: Cell }>();

/** The filled forms beside their explanation, checked item by item: `formsApi.forms`, `picture`, `check`. */
export function FormsPage({ id, cell: at, goal }: { id: string; cell?: string; goal?: Goal }) {
  const { t, locale } = useI18n();
  const { interview } = useInterview(id);
  const [view, setView] = useState<FormsView>();
  const [failed, setFailed] = useState<unknown>();
  const [known, setKnown] = useState<Known>({ documents: [], answers: [] });
  const [busy, setBusy] = useState(false);
  /** Why something could not be confirmed, and where. */
  const [refused, setRefused] = useState<{ at?: string; error: unknown }>();
  const [renewed, setRenewed] = useState(false);
  const [back, setBack] = useState<{ at: string; cell?: Cell }>();
  const answer = useRef<HTMLDivElement>(null);
  const after = useAfterDraw();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => void (alive.current = false);
  }, []);

  const load = useCallback(async () => {
    setFailed(undefined);
    try {
      const now = await afterSaving((one) => formsApi.forms(one, goal))(id);
      if (alive.current) setView(now);
    } catch (error) {
      if (alive.current) setFailed(error);
    }
  }, [id, goal]);
  useEffect(() => void load(), [load]);

  // What stands in a box or an answer is shown beside its name. Without it the name and the link are still there.
  const figures = view?.figures;
  useEffect(() => {
    if (figures === undefined) return;
    void Promise.allSettled([api.documents(id), api.returnQuestions(id)]).then(([papers, asked]) => {
      if (!alive.current) return;
      setKnown({ documents: papers.status === "fulfilled" ? papers.value.documents : [], answers: asked.status === "fulfilled" ? asked.value.questions : [] });
    });
  }, [id, figures]);

  // Back from correcting something: the same place again, once the new forms are there.
  useEffect(() => {
    const before = left.get(id);
    if (!view || !before) return;
    left.delete(id);
    if (at !== undefined || before.goal !== view.goal) return;
    setBack(before);
    navigate(formsPath(id, before.at, goal), { replace: true });
  }, [view === undefined]);

  const f = useMemo(() => {
    if (!view) return undefined;
    const words = makeWords(t, locale, { id, year: view.year, interview, back: backTo("forms", view.goal === view.goals[0] ? undefined : view.goal), documents: view.documents.map((d) => ({ ...d, payer: d.payer ?? "" })) });
    return makeFacts(words, view, { documents: known.documents, answers: [...(interview?.questions ?? []), ...known.answers] });
    // t changes with the language alone
  }, [view, locale, id, interview, known]);
  const stops = useMemo(() => (view ? stopsOf(view) : []), [view]);

  /** Sends a change. Gives what the server refused, or nothing once it is done. */
  const send = async (change: (now: FormsView) => Promise<FormsView>): Promise<{ view: FormsView } | { error: unknown }> => {
    try {
      const now = await change(view!);
      if (alive.current) setView(now);
      return { view: now };
    } catch (error) {
      if (error instanceof ApiError && error.code === "changed_elsewhere") {
        if (alive.current) setRenewed(true);
        await load();
        after(() => answer.current?.focus());
      }
      return { error };
    }
  };
  const mark = async (items: Item[], checked: boolean, then?: (now: FormsView) => void) => {
    setBusy(true);
    setRefused(undefined);
    setRenewed(false);
    const said = await send((now) => formsApi.check(id, now, items, checked));
    if (!alive.current) return false;
    setBusy(false);
    if ("view" in said) then?.(said.view);
    else if (!(said.error instanceof ApiError && said.error.code === "changed_elsewhere")) setRefused({ at, error: said.error });
    return "view" in said;
  };
  const match = (stop: Stop) =>
    void mark(leftAt(stop), true, (now) => {
      setBack(undefined);
      // The person may have gone somewhere else meanwhile.
      if (window.location.hash !== `#${formsPath(id, at, goal)}`) return;
      navigate(formsPath(id, nextLeft(stopsOf(now), stop.at)?.at, goal), { replace: true });
    });

  if (!view || !f) {
    const blanks = blanksIn(failed);
    const damaged = failed instanceof ApiError && failed.code === "review_damaged";
    return (
      <>
        <BackToReturn id={id} />
        <PageHeader title={t("nav.forms")} />
        {blanks ? (
          <BlankForms forms={blanks} form={makeWords(t, locale, { id, year: 0, documents: [] }).form} onDone={() => void load()} />
        ) : damaged ? (
          <Alert tone="error" role="alert">
            <p className="font-semibold">{t("forms.damaged.title")}</p>
            <p>{t("forms.damaged.body")}</p>
            <Button variant="outline" className="mt-3" onClick={() => void formsApi.forgetChecked(id).then(load, setFailed)}>
              {t("forms.damaged.action")}
            </Button>
          </Alert>
        ) : failed !== undefined ? (
          <ErrorNote error={failed} title={t("forms.load_failed")} onRetry={() => void load()} />
        ) : (
          <div className="space-y-6">
            <p role="status">{t("forms.loading")}</p>
            <Skeleton className="h-40 rounded-2xl" />
            <Skeleton className="h-72 rounded-2xl" />
          </div>
        )}
      </>
    );
  }

  const target = at === undefined ? undefined : find(view, stops, at);
  const news = renewed && (
    <div ref={answer} tabIndex={-1} className="outline-none">
      <Alert role="alert">{t("forms.changed_elsewhere")}</Alert>
    </div>
  );
  if (!target)
    return (
      <>
        <BackToReturn id={id} />
        <Overview
          f={f}
          stops={stops}
          note={
            <div className="space-y-3 empty:hidden">
              {failed !== undefined && <ErrorNote error={failed} onRetry={() => void load()} />}
              {news}
              {at !== undefined && view.sheets.length > 0 && <Alert role="status">{t("forms.gone")}</Alert>}
            </div>
          }
        />
      </>
    );
  const cell = target.kind === "stop" ? target.cell : undefined;
  // A place that was confirmed says by itself what stood there and what stands there now.
  const told = cell?.state === "changed" && String(cell.before) === String(back?.cell?.value);
  const was = back?.at === at && !told ? back : undefined;
  return (
    <Reader
      f={f}
      stops={stops}
      target={target}
      busy={busy}
      error={failed ?? (refused?.at === at ? refused?.error : undefined)}
      back={
        <>
          {news}
          {was && (
            <Alert role="status">
              <p className="font-semibold">{t("forms.back.title")}</p>
              {cell && was.cell && cell.kind !== "box" && (
                <p>
                  {String(cell.value) === String(was.cell.value)
                    ? t("forms.back.same", { now: f.show(cell.kind, cell.value) })
                    : t("forms.back.changed", { before: f.show(was.cell.kind, was.cell.value), now: f.show(cell.kind, cell.value) })}
                </p>
              )}
            </Alert>
          )}
        </>
      }
      mark={mark}
      match={match}
      onCorrect={() => at !== undefined && left.set(id, { at, goal: view.goal, cell })}
      onExplanation={async (text) => {
        const said = await send((now) => formsApi.saveExplanation(id, now.revision, text));
        return "view" in said ? undefined : said.error;
      }}
    />
  );
}

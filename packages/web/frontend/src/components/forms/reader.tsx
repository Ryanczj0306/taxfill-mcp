import { ArrowLeft } from "lucide-react";
import { useEffect, useId, useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode } from "react";
import { GoLink } from "@/components/checkup/parts";
import { ErrorNote } from "@/components/common";
import { LeaveGuard } from "@/components/export/leave";
import { Button } from "@/components/ui/button";
import type { Item } from "@/lib/forms";
import { backTo, Link, navigate, paperPath, withBack } from "@/lib/router";
import { cn } from "@/lib/utils";
import { askAbout, Explain, WhereToCorrect } from "./explain";
import type { Facts } from "./facts";
import { addressOf, checkedAt, leftAt, nextLeft, PART_II, WORDS, type Stop, type Target } from "./order";
import { blankName, BlankPanel, PartTwo, SheetList, StatementPages, StatementPanel, WordReasons, WordsPanel } from "./panels";
import { Paper, type Fit } from "./picture";
import { StateMark } from "./state";

/** Beside each other from here on: 1280 px. Tailwind's `xl`. */
const WIDE = "(min-width: 80rem)";
const watch = (listener: () => void) => {
  const query = window.matchMedia?.(WIDE);
  query?.addEventListener("change", listener);
  return () => query?.removeEventListener("change", listener);
};
const useWide = () => useSyncExternalStore(watch, () => window.matchMedia?.(WIDE).matches ?? false);
/** A key or a click that was meant for the place before must not confirm the one that has just come. */
const TOO_SOON = 300;
/** So low is a phone held sideways, or a window at 200%: the strip is lower there and the bar does not cover the item (`low:` in styles.css). */
const LOW = "(max-height: 32rem)";
/** Kept while the person goes from place to place. */
let large = false;

type Props = {
  f: Facts;
  stops: Stop[];
  target: Target;
  busy: boolean;
  error: unknown;
  /** The place is one that the person has corrected something for: what stood there before. */
  back?: ReactNode;
  mark: (items: Item[], checked: boolean) => Promise<boolean>;
  /** Marks what is left here and goes on. */
  match: (stop: Stop) => void;
  /** The person goes to correct something, and comes back to this place. */
  onCorrect: () => void;
  onExplanation: (text: string | null) => Promise<unknown>;
};

/** One place on the forms: left the page as it will be printed, right why each amount stands there. */
export function Reader({ f, stops, target, busy, error, back, mark, match, onCorrect, onExplanation }: Props) {
  const { t, view } = f;
  const wide = useWide();
  const stop = target.kind === "stop" ? target.stop : undefined;
  const sheet = stop?.sheet ?? (target.kind === "stop" ? "" : target.sheet);
  const one = target.kind === "stop" ? target.cell : undefined;
  const single = stop && stop.cells.length === 1 && stop.at !== addressOf(sheet, WORDS) ? stop.cells[0] : undefined;
  const at = target.kind === "sheet" ? sheet : target.kind === "blank" ? addressOf(sheet, target.blank.line) : one ? addressOf(sheet, one.line) : stop!.at;
  const own = stop !== undefined && stop.pages.length > 0;
  const known = view.sheets.find(({ key }) => key === sheet);

  // ── the picture ──
  const place = target.kind === "blank" ? target.blank : (one ?? stop?.cells[0]);
  const chosen = target.kind === "blank" ? [target.blank.line] : one ? [one.line] : (stop?.cells.map(({ line }) => line) ?? []);
  /** Another page than that of the place, to look at. */
  const [turned, setTurned] = useState<{ at: string; page: number }>();
  const page = turned?.at === at ? turned.page : (place?.page ?? 1);
  const [zoomed, setZoomed] = useState(large);
  /** On a phone: the whole page instead of the strip. */
  const [whole, setWhole] = useState(false);
  const [state, setState] = useState<"loading" | "shown" | "failed">("loading");
  const fit: Fit = wide ? (zoomed ? "large" : "page") : whole ? (zoomed ? "large" : "page") : "strip";
  const pageName = (n: number) => t("forms.page", { form: f.title(sheet), page: f.pageNo(sheet, n) });
  const pictured = !own && (wide || target.kind !== "sheet");

  // ── going on ──
  const [wrong, setWrong] = useState<string>();
  /** The words of Part II that are being typed. */
  const [draft, setDraft] = useState<string>();
  // Another place ends it. Not in an effect: that also ran when the window became wider or narrower, and after a quick first click.
  const [draftAt, setDraftAt] = useState(at);
  if (draftAt !== at) {
    setDraftAt(at);
    setDraft(undefined);
  }
  const typing = draft !== undefined;
  const shown = useRef(0);
  const body = useRef<HTMLDivElement>(null);
  const picture = useRef<HTMLDivElement>(null);
  // Another amount at the same place is as new to the person as another place.
  useEffect(() => void (shown.current = performance.now()), [at, view.figures]);
  useEffect(() => {
    const row = wide && one && !single ? [...(body.current?.querySelectorAll<HTMLElement>("[data-line]") ?? [])].find(({ dataset }) => dataset.line === one.line) : undefined;
    if (row) row.scrollIntoView?.({ block: "nearest" });
    else body.current?.scrollTo?.({ top: 0 });
    if (wide || !window.matchMedia?.(LOW).matches) return;
    // After the page itself has gone to its top.
    const frame = requestAnimationFrame(() => picture.current?.scrollIntoView?.({ block: "start" }));
    return () => cancelAnimationFrame(frame);
  }, [at, wide]);
  const left = stop ? leftAt(stop) : [];
  const checked = stop ? checkedAt(stop) : [];
  const next = nextLeft(stops, stop?.at);
  const go = (to: string | undefined) => navigate(f.path(to), { replace: to !== undefined && target.kind !== "sheet" });
  const confirm = () => {
    if (busy || typing || !stop || performance.now() - shown.current < TOO_SOON) return;
    if (left.length > 0) match(stop);
    else go(next?.at);
  };
  const notRight = useRef<HTMLButtonElement>(null);
  const step = (by: 1 | -1) => {
    // From a list to its first place; from an empty place to those around it on the same sheet.
    const here = stop ? stops.indexOf(stop) : stops.findIndex((one) => one.sheet === sheet) - (by === 1 ? 1 : 0);
    const to = stops[here + by];
    if (to) go(to.at);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const on = event.target as HTMLElement;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || on.closest("textarea, input, select, dialog")) return;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") step(1);
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") step(-1);
    else if (event.key === "Escape" && wrong === at) {
      setWrong(undefined);
      notRight.current?.focus();
    } else if (event.key === "Escape") go(target.kind === "sheet" || own ? undefined : sheet);
    // Elsewhere Enter does what the link or button does that has the focus.
    else if (event.key === "Enter" && on.tagName === "H1" && stop) event.repeat || confirm();
    else return;
    event.preventDefault();
  };

  const alone = wide || single ? undefined : one;
  const wordsTitle = t("forms.words.title", { form: f.title(sheet) });
  const title =
    target.kind === "sheet" ? t("forms.lines", { form: f.title(sheet) })
    : target.kind === "blank" ? blankName(f, sheet, target.blank)
    : own ? f.title(sheet)
    : single ? f.called(sheet, single.line)
    // Below the strip of a phone the list is far down, so the place in the frame is named here.
    : alone ? f.called(sheet, alone.line)
    : wordsTitle;
  useEffect(() => {
    document.title = `${title} · ${t("app.name")}`;
  }, [title, f.locale]);

  const id = useId();
  const named = single ?? (target.kind === "blank" ? target.blank : alone);
  /** What stands there, below its name. What a tick says is its name. */
  const value = single && single.line !== PART_II.line ? single : alone && alone.kind !== "box" ? alone : undefined;
  const asked = typing ? "forms.part2.open" : !stop || left.length === 0 ? undefined : own ? "forms.ask.statement" : single ? askAbout(single) : "forms.ask.words";
  const { progress } = view;
  return (
    <div
      onKeyDown={onKeyDown}
      className="flex flex-col gap-3 max-xl:min-h-dvh xl:-my-6 xl:mx-[max(calc(50%-50rem),calc(50%-50vw+9.75rem))] xl:h-[calc(100dvh-3rem)]"
    >
      {typing && draft !== view.explanation?.text && <LeaveGuard active body="forms.leave.body" go="forms.leave.go" />}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 text-small">
        <Link to={f.path(target.kind === "sheet" || own ? undefined : sheet)} className="inline-flex min-h-11 items-center gap-1.5 text-accent underline-offset-4 hover:underline">
          <ArrowLeft aria-hidden="true" className="size-4" />
          {target.kind === "sheet" || own ? t("forms.all") : t("forms.lines", { form: f.title(sheet) })}
        </Link>
        <p role="status" className="text-muted">{t("forms.progress", { done: progress.checked, total: progress.items })}</p>
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-4 xl:grid xl:grid-cols-[minmax(0,58fr)_minmax(0,42fr)] xl:grid-rows-[minmax(0,1fr)] xl:gap-6">
        {wide && own && (
          // Up and down scroll the page once it has the focus; elsewhere they go from place to place.
          <div tabIndex={0} role="group" aria-label={title} onKeyDown={(event) => /^Arrow(Up|Down)$/.test(event.key) && event.stopPropagation()} className="min-h-0 overflow-y-auto">
            <StatementPages f={f} pages={stop.pages} />
          </div>
        )}
        {pictured && (
          <div ref={picture} className="flex min-h-0 flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-small text-muted">{pageName(page)}</p>
              <div className="flex flex-wrap gap-2">
                {(wide || whole) &&
                  known && known.pages > 1 &&
                  Array.from({ length: known.pages }, (_, i) => i + 1).map((n) => (
                    <Button key={n} variant="outline" className={cn("min-h-9 min-w-9 px-2.5 py-1", n === page && "border-accent bg-accent-soft text-accent")} aria-label={pageName(n)} aria-pressed={n === page} onClick={() => setTurned({ at, page: n })}>
                      {f.pageNo(sheet, n)}
                    </Button>
                  ))}
                {(wide || whole) && (
                  <Button variant="outline" className="min-h-9 px-3 py-1" onClick={() => setZoomed((large = !zoomed))}>
                    {t(zoomed ? "forms.picture.smaller" : "forms.picture.larger")}
                  </Button>
                )}
                {!wide && (
                  <Button variant="outline" className="min-h-9 px-3 py-1" onClick={() => setWhole(!whole)}>
                    {t(whole ? "forms.picture.strip" : "forms.picture.whole")}
                  </Button>
                )}
              </div>
            </div>
            <Paper
              id={f.id}
              view={view}
              sheet={sheet}
              page={page}
              chosen={chosen}
              fit={fit}
              onPick={(line) => go(addressOf(sheet, line))}
              onState={setState}
              className={cn(fit === "strip" ? "h-36 low:h-24" : !wide && "max-h-[70dvh]", wide && "min-h-0 flex-1")}
            />
            <p role="status" className="text-fine text-muted empty:hidden">
              {state === "failed" ? t("forms.picture.failed") : place && place.rects.length === 0 && t("forms.picture.none")}
            </p>
          </div>
        )}

        <div className="flex min-h-0 flex-1 flex-col">
          <div ref={body} className="flex-1 space-y-5 pb-6 xl:min-h-0 xl:overflow-y-auto xl:pr-3">
            <header className="space-y-1.5">
              {named && <p className="text-fine text-muted">{f.at(sheet, named.line)}</p>}
              <h1 key={at} tabIndex={-1} aria-describedby={[value && `${id}-value`, stop && `${id}-state`].filter(Boolean).join(" ") || undefined} className="scroll-mt-4 text-heading font-semibold outline-none">
                {title}
              </h1>
              {value && (
                <p id={`${id}-value`} lang={value.kind === "text" ? "en" : undefined} className={cn("font-semibold tabular-nums wrap-anywhere", value.kind === "text" ? "text-lead" : "text-figure")}>
                  {f.show(value.kind, value.value)}
                </p>
              )}
              {stop && (
                <p id={`${id}-state`}>
                  <StateMark state={(one ?? stop).state} />
                </p>
              )}
            </header>
            {back}
            {/* Above the explanation: this is what the person has just asked for. */}
            {stop && wrong === at && <Correct f={f} stop={stop} one={one} onCorrect={onCorrect} />}
            {target.kind === "sheet" ? (
              <SheetList f={f} sheet={sheet} />
            ) : target.kind === "blank" ? (
              <>
                <BlankPanel f={f} sheet={sheet} blank={target.blank} onGo={onCorrect} />
                {addressOf(sheet, target.blank.line) === addressOf(PART_II.sheet, PART_II.line) && <PartTwo f={f} draft={draft} setDraft={setDraft} onSave={onExplanation} />}
              </>
            ) : stop && own ? (
              <>
                <StatementPanel f={f} pages={stop.pages} />
                {!wide && <StatementPages f={f} pages={stop.pages} />}
              </>
            ) : single ? (
              <>
                {at === addressOf(PART_II.sheet, PART_II.line) && <PartTwo f={f} draft={draft} setDraft={setDraft} onSave={onExplanation} />}
                <Explain f={f} sheet={sheet} cell={single} />
              </>
            ) : (
              <>
                {alone && <WordReasons f={f} sheet={sheet} cell={alone} />}
                {title !== wordsTitle && <h2 className="font-semibold">{wordsTitle}</h2>}
                <WordsPanel f={f} sheet={sheet} cells={target.stop.cells} state={target.stop.state} chosen={one?.line} above={alone?.line} />
              </>
            )}
          </div>

          <div className="sticky bottom-0 z-10 low:static -mx-4 space-y-2 border-t border-line bg-bg px-4 py-3 sm:-mx-8 sm:px-8 xl:static xl:mx-0 xl:px-0">
            {error !== undefined && <ErrorNote error={error} />}
            {asked && <p className="text-small">{t(asked)}</p>}
            {!typing && <div className="flex flex-wrap items-center gap-2">
              {stop ? (
                <Button onClick={(event) => event.detail > 1 || confirm()} aria-disabled={busy || undefined} className="min-w-40 max-sm:flex-1">
                  {t(
                    busy ? "forms.saving"
                    : left.length === 0 ? (next ? "forms.next" : "forms.finish")
                    : left.length > 1 ? "forms.match.all"
                    : next ? "forms.match" : "forms.match.last",
                  )}
                </Button>
              ) : (
                <Button onClick={(event) => event.detail > 1 || go(nextHere(stops, sheet)?.at ?? next?.at)} className="min-w-40 max-sm:flex-1">
                  {t(next ? "forms.next" : "forms.finish")}
                </Button>
              )}
              {stop && (
                <Button ref={notRight} variant="outline" aria-expanded={wrong === at} onClick={() => setWrong(wrong === at ? undefined : at)}>
                  {t("forms.not_right")}
                </Button>
              )}
              {left.length === 0 && checked.length > 0 && (
                <Button variant="ghost" onClick={() => busy || void mark(checked, false)}>
                  {t("forms.undo")}
                </Button>
              )}
            </div>}
            {stop && !typing && <p className="hidden text-fine text-muted xl:block">{t("forms.keys")}</p>}
          </div>
        </div>
      </div>
    </div>
  );
}

/** From the list of a sheet, its own first item. */
const nextHere = (stops: Stop[], sheet: string) => stops.find((stop) => stop.sheet === sheet && leftAt(stop).length > 0);

function Correct({ f, stop, one, onCorrect }: { f: Facts; stop: Stop; one: Stop["cells"][number] | undefined; onCorrect: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.focus({ preventScroll: true });
    box.current?.scrollIntoView?.({ block: "nearest" });
  }, []);
  // A page of ours is made from the same answers as the sheet of its places.
  const cells = one ? [one] : stop.cells;
  return (
    <div ref={box} tabIndex={-1} className="outline-none">
      <h2 className="mb-2 font-semibold">{f.t("forms.wrong.title")}</h2>
      {stop.pages.length > 0 ? (
        <div className="space-y-1 rounded-xl border border-accent bg-accent-soft p-4 text-small" onClick={(event) => (event.target as HTMLElement).closest("a") && onCorrect()}>
          <p>{f.t("forms.wrong.page")}</p>
          {[{ to: withBack(paperPath(f.id, undefined, f.goal), backTo("forms", f.goal)), text: f.t("paper.title") }, f.link("identity"), f.link("questions"), f.link("documents")].map((to) => (
            <div key={to.to}>
              <GoLink go={to} />
            </div>
          ))}
        </div>
      ) : (
        <WhereToCorrect f={f} sheet={stop.sheet} cells={cells} onGo={onCorrect} />
      )}
    </div>
  );
}

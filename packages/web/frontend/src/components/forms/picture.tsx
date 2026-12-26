import { useEffect, useRef, useState } from "react";
import { formsApi, isLeft, type FormsView, type Place } from "@/lib/forms";
import { cn } from "@/lib/utils";

/** Pictures of this packet that were fetched already, the newest last. They have amounts on them and stay in memory only. */
const kept = new Map<string, Promise<Blob>>();
const MOST = 16;
type Shown = Pick<FormsView, "goal" | "figures">;
function picture(id: string, view: Shown, sheet: string, page: number, width: number): Promise<Blob> {
  const packet = JSON.stringify([id, view.goal, view.figures]);
  const key = `${packet} ${sheet} ${page} ${width}`;
  const before = kept.get(key);
  if (before) return before;
  for (const old of kept.keys()) if (!old.startsWith(packet) || kept.size >= MOST) kept.delete(old);
  const asked = formsApi.picture(id, view, sheet, page, width);
  kept.set(key, asked);
  asked.catch(() => kept.delete(key));
  return asked;
}
export const forgetPictures = () => kept.clear();

/** The dots to ask for: enough for the screen, in few steps, so that a window that is resized asks for little. */
const dots = (shown: number) => Math.min(2400, Math.max(900, Math.ceil((shown * window.devicePixelRatio) / 300) * 300));
/** One form is printed across the page. */
const LANDSCAPE = new Set(["sched_nec"]);

export type Fit = "page" | "large" | "strip";
/** `strip`: a slice of the page that can be read on a phone. */
const WIDTH: Record<Fit, string> = { page: "w-full", large: "w-[170%]", strip: "w-[max(100%,54rem)]" };

/**
 * One page as it will be printed, with a calm frame round the chosen places. All of it is also in the list and the
 * explanation beside it, so it is for the eye and the mouse alone.
 */
export function Paper({ id, view, sheet, page, chosen, fit, onPick, onState, className }: {
  id: string;
  view: FormsView;
  sheet: string;
  page: number;
  /** The lines in the frame. */
  chosen: string[];
  fit: Fit;
  onPick: (line: string) => void;
  onState: (state: "loading" | "shown" | "failed") => void;
  className?: string;
}) {
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const place = `${sheet} ${page}`;
  const [drawn, setDrawn] = useState<{ place: string; figures: string }>();
  const tell = useRef(onState);
  tell.current = onState;

  useEffect(() => {
    let gone = false;
    const width = dots(canvas.current?.parentElement?.clientWidth ?? 0);
    tell.current("loading");
    const draw = async () => {
      const bitmap = await createImageBitmap(await picture(id, view, sheet, page, width));
      const on = canvas.current;
      if (!gone && on) {
        on.width = bitmap.width;
        on.height = bitmap.height;
        on.getContext("2d")?.drawImage(bitmap, 0, 0);
        setDrawn({ place, figures: view.figures });
        tell.current("shown");
      }
      bitmap.close();
    };
    draw().catch(() => gone || tell.current("failed"));
    return () => void (gone = true);
    // Confirming an item gives a new view with the same pictures.
  }, [id, view.goal, view.figures, sheet, page, fit]);

  const places: (Place & { left?: boolean; failed?: boolean; tick?: boolean })[] = [
    ...(view.cells[sheet] ?? []).map((cell) => ({ ...cell, left: isLeft(cell), failed: cell.state === "failed", tick: cell.kind === "box" })),
    ...(view.blanks[sheet] ?? []),
  ].filter((one) => one.page === page);

  const start = chosen.map((line) => places.find((one) => one.line === line)).find((one) => one?.rects[0]);
  const first = start?.rects[0];
  useEffect(() => {
    const box = scroller.current;
    const paper = canvas.current?.parentElement;
    if (!box || !paper) return;
    if (!first) return void box.scrollTo?.({ left: 0, top: 0 });
    const [left, top] = [first.left * paper.clientWidth, first.top * paper.clientHeight];
    const [right, bottom] = [left + first.width * paper.clientWidth, top + first.height * paper.clientHeight];
    const EDGE = 24;
    // Nothing moves while the place is in view.
    const outside = (from: number, to: number, start: number, size: number) => from < start + EDGE || to > start + size - EDGE;
    const x = outside(left, start?.tick && fit === "strip" ? left + box.clientWidth / 2 : right, box.scrollLeft, box.clientWidth);
    const y = outside(top, bottom, box.scrollTop, box.clientHeight);
    if (x || y)
      box.scrollTo?.({
        // The words of a line stand left of its amount, and those of a tick as a rule right of it, so a strip shows more of
        // that side. A long place is read from its start, and so is one that is taller than the strip.
        left: !x ? box.scrollLeft : start?.tick ? left - box.clientWidth / 5 : right - left > box.clientWidth / 2 ? left - EDGE : right - box.clientWidth + EDGE,
        top: !y ? box.scrollTop : bottom - top > box.clientHeight - 2 * EDGE ? top - EDGE : (top + bottom - box.clientHeight) / 2,
        // A page that is new here opens at the place. From one place to the next the eye can follow.
        behavior: drawn?.place === place ? "auto" : "instant",
      });
  }, [place, chosen.join(" "), fit, first === undefined]);

  return (
    <div ref={scroller} aria-hidden="true" tabIndex={-1} data-paper={place} data-shown={drawn?.place === place && drawn.figures === view.figures}
      className={cn("overflow-auto scroll-smooth rounded-lg border border-line bg-sunken outline-none", className)}>
      <div className={cn(// Paper is white in the dark too, so the frames keep the colours of the light theme (styles.css).
        "relative bg-white [--accent:#0b5d57] [--danger:#a3271d]", LANDSCAPE.has(sheet) ? "aspect-[11/8.5]" : "aspect-[8.5/11]", WIDTH[fit])}>
        <canvas
          ref={canvas}
          // Another page is not shown under these frames. The same page stays, paler, until its new amounts are there.
          className={cn("absolute inset-0 size-full", drawn?.place !== place ? "opacity-0" : drawn.figures !== view.figures && "opacity-50")}
        />
        {places.flatMap(({ line, rects, left, failed }) =>
          rects.map((rect, i) => (
            <div
              key={`${line} ${i}`}
              data-place={`${sheet}.${line}`}
              data-chosen={chosen.includes(line) || undefined}
              onClick={() => onPick(line)}
              className={cn(
                "absolute cursor-pointer rounded-[2px] hover:bg-accent/10",
                chosen.includes(line)
                  ? // At the size of the page the rows stand so close that a frame outside the cell would cut their digits.
                    cn("bg-accent/10 outline-2 outline-accent", fit !== "page" && "outline-offset-2")
                  : failed ? "outline-2 outline-offset-1 outline-danger" : // Under the cell, so that no digit is crossed.
                    left && "shadow-[0_2px_0_0_var(--accent)]",
              )}
              style={{ left: `${rect.left * 100}%`, top: `${rect.top * 100}%`, width: `${rect.width * 100}%`, height: `${rect.height * 100}%` }}
            />
          )),
        )}
      </div>
    </div>
  );
}

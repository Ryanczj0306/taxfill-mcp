import { ArrowLeft, ArrowRight, ExternalLink } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useIsEstimate } from "@/app-context";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useI18n, type MessageKey } from "@/i18n";
import type { Citation } from "@/lib/api";
import { safeUrl } from "@/lib/format";
import { backPage, backPath, hasStayed, Link, type Back } from "@/lib/router";
import { errorText } from "@/lib/text";

export function PageHeader({ title, intro, aside }: { title: string; intro?: string; aside?: ReactNode }) {
  const { t } = useI18n();
  useEffect(() => {
    document.title = `${title} · ${t("app.name")}`;
  }, [title, t]);
  // A page that swaps its loading heading for the real one must not drop the focus it was given.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (moved && document.activeElement === document.body) heading.current?.focus({ preventScroll: true });
  }, []);
  return (
    <header className="mb-8 flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0 max-w-[42rem]">
        <h1 ref={heading} tabIndex={-1} className="text-title font-semibold tracking-tight">
          {title}
        </h1>
        {intro && <p className="mt-2 text-lead text-muted">{intro}</p>}
      </div>
      {aside}
    </header>
  );
}

export function ErrorNote({ error, title, onRetry }: { error: unknown; title?: string; onRetry?: () => void }) {
  const { t } = useI18n();
  const { text, code } = errorText(t, error);
  return (
    <Alert tone="error" role="alert">
      <p className="font-semibold">{title ?? t("error.title")}</p>
      <p>{text}</p>
      {code && <p className="mt-1 text-fine text-muted">{t("common.error_code", { code })}</p>}
      {onRetry && (
        <Button variant="outline" className="mt-3" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      )}
    </Alert>
  );
}

export function LoadingText() {
  const { t } = useI18n();
  return (
    <p role="status" className="sr-only">
      {t("common.loading")}
    </p>
  );
}

// Official titles can run to a paragraph. What names the place stays, up to its page; a quotation behind it goes.
export function shortTitle(title: string): string {
  if (title.length <= 70) return title;
  const page = /^[^"'\u201c\u2018]*?\bpp?\. \d+(?:[-\u2013]\d+)?(?=: |,? ?\(?["'\u201c\u2018])/.exec(title)?.[0];
  const cut = [...title.matchAll(/ \((?=["'\u201c\u2018])|: | \u2014 |(?<![A-Z]|\b[A-Z][a-z]{1,2})\. (?=[A-Z])/g)].find((m) => m.index > 20)?.index;
  return page ?? title.slice(0, cut);
}

/** A page on the internet, in a tab of its own. */
export function OutsideLink({ url, children }: { url: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <a href={url} target="_blank" rel="noreferrer noopener" className="inline-flex py-1 text-accent underline underline-offset-2 hover:text-accent-hover">
      {/* One child: the number of a list then stands beside its first line. */}
      <span>
        {children}
        <ExternalLink aria-hidden="true" className="ml-1 inline size-3.5" />
        <span className="sr-only"> {t("common.new_tab")}</span>
      </span>
    </a>
  );
}

export function Sources({ citations }: { citations: Citation[] | null | undefined }) {
  const { t } = useI18n();
  const links = (citations ?? []).flatMap((c) => {
    const url = safeUrl(c.url);
    return url ? [{ ...c, url }] : [];
  });
  if (links.length === 0) return null;
  return (
    <div className="text-fine text-muted">
      <p>{t("practice.sources")}</p>
      <ul>
        {links.map((c) => (
          <li key={c.url + c.title}>
            <OutsideLink url={c.url}>
              <span lang="en" className="wrap-anywhere">{shortTitle(c.title)}</span>
            </OutsideLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="space-y-2">
      {items.map((item, i) => (
        <li key={`${i} ${item}`} className="flex gap-3">
          <span aria-hidden="true" className="mt-[0.7em] size-1.5 shrink-0 rounded-full bg-accent" />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  );
}

export function ArrowText({ children }: { children: ReactNode }) {
  return (
    <>
      {children}
      <ArrowRight aria-hidden="true" />
    </>
  );
}

const BACK_NAME: Record<ReturnType<typeof backPage>, MessageKey> = {
  questions: "checkup.part.questions",
  results: "checkup.part.results",
  draft: "amendment.title",
  calculation: "nav.calculation",
  forms: "nav.forms",
  export: "nav.export",
};
/** The name of the page that a way back leads to. */
function useBackName(id: string) {
  const { t } = useI18n();
  const estimate = useIsEstimate(id);
  return (back: Back) => t("way.back", { place: t(estimate && backPage(back) === "export" ? "nav.export.estimate" : BACK_NAME[backPage(back)]) });
}
/** The link above a page's heading. With `back` it leads to the page that sent the person here for one thing. */
export function UpLink({ id, back, to, children }: { id: string; back?: Back; to: string; children: ReactNode }) {
  const named = useBackName(id);
  return (
    <Link
      to={back ? backPath(id, back) : to}
      className="mb-4 inline-flex items-center gap-1.5 py-1 text-small text-accent underline-offset-4 hover:underline"
    >
      <ArrowLeft aria-hidden="true" className="size-4" />
      {back ? named(back) : children}
    </Link>
  );
}

/** Where a page leads on to: the part after it, or with `back` the page that sent the person here for one thing. */
export type Way = { to: string; text: string; back?: true };
export function useWay(id: string, back: Back | undefined) {
  const { t } = useI18n();
  const named = useBackName(id);
  return (to: string, part: MessageKey): Way =>
    back
      ? { to: backPath(id, back), text: named(back), back: true }
      : { to, text: t("interview.next", { title: t(part) }) };
}
export function WayText({ way }: { way: Way }) {
  if (!way.back) return <ArrowText>{way.text}</ArrowText>;
  return (
    <>
      <ArrowLeft aria-hidden="true" />
      {way.text}
    </>
  );
}
export function WayLink({ way }: { way: Way }) {
  return (
    <Link
      to={way.to}
      className="inline-flex min-h-11 items-center gap-1.5 text-accent underline underline-offset-4 hover:text-accent-hover [&_svg]:size-4"
    >
      <WayText way={way} />
    </Link>
  );
}

/** Runs something, such as moving the focus, once the change made together with it has been drawn. A fixed wait is
 *  sometimes too short: then the target is not there yet, and the browser drops the focus. */
export function useAfterDraw(): (then: () => void) => void {
  const [next, setNext] = useState<{ then: () => void }>();
  useEffect(() => next?.then(), [next]);
  return useCallback((then) => setNext({ then }), []);
}

/** Goes to a part of the page that a link names, as soon as it is there: it can come with an answer of the server.
 *  `sheet` is what the page is drawn from: a newer one can put more above the part before the person has done anything. */
export function useGoTo(target: string | undefined, there: boolean, sheet: unknown): void {
  const show = (id: string) => {
    const part = document.getElementById(id);
    part?.scrollIntoView({ block: "start" });
    part?.focus({ preventScroll: true });
  };
  useEffect(() => {
    if (target === undefined || !there) return;
    // After the focus on the heading of a new page.
    const frame = requestAnimationFrame(() => show(target));
    return () => cancelAnimationFrame(frame);
  }, [target, there]);
  useEffect(() => {
    if (target !== undefined && document.activeElement?.id === target) show(target);
  }, [sheet]);
}

let moved = false;

/** Move focus to the new page's heading, but leave it alone on the first load. */
export function useFocusHeading(place: string): void {
  const last = useRef(place);
  useEffect(() => {
    if (last.current === place) return;
    last.current = place;
    if (hasStayed()) return;
    moved = true;
    window.scrollTo(0, 0);
    document.querySelector<HTMLElement>("main h1")?.focus({ preventScroll: true });
  }, [place]);
}

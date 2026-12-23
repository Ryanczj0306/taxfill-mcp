import { ArrowRight, ExternalLink } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useI18n, type MessageKey } from "@/i18n";
import type { Citation } from "@/lib/api";
import { safeUrl } from "@/lib/format";
import { Link } from "@/lib/router";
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

// Official titles can run to a paragraph. The part before the first bracket or colon names the document.
function shortTitle(title: string): string {
  const cut = title.length > 70 ? [...title.matchAll(/,? \(|: /g)].find((m) => m.index > 20)?.index : undefined;
  return title.slice(0, cut);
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
            <a
              href={c.url}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-block py-1 text-accent underline underline-offset-2 hover:text-accent-hover"
            >
              <span lang="en" className="wrap-anywhere">{shortTitle(c.title)}</span>
              <ExternalLink aria-hidden="true" className="ml-1 inline size-3.5" />
              <span className="sr-only"> {t("common.new_tab")}</span>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="space-y-2">
      {items.map((item) => (
        <li key={item} className="flex gap-3">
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

/** "Next: Results", from one part of a return to the one after it. */
export function NextPart({ to, part }: { to: string; part: MessageKey }) {
  const { t } = useI18n();
  return (
    <Link
      to={to}
      className="inline-flex min-h-11 items-center gap-1.5 text-accent underline underline-offset-4 hover:text-accent-hover [&_svg]:size-4"
    >
      <ArrowText>{t("interview.next", { title: t(part) })}</ArrowText>
    </Link>
  );
}

let moved = false;

/** Move focus to the new page's heading, but leave it alone on the first load. */
export function useFocusHeading(place: string): void {
  const last = useRef(place);
  useEffect(() => {
    if (last.current === place) return;
    last.current = place;
    moved = true;
    window.scrollTo(0, 0);
    document.querySelector<HTMLElement>("main h1")?.focus({ preventScroll: true });
  }, [place]);
}

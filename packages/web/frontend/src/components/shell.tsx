import {
  Calculator,
  FileText,
  FileCheck,
  Files,
  FileStack,
  History,
  Landmark,
  ListChecks,
  House,
  Lock,
  Menu,
  Printer,
  Download,
  MessageCircleQuestion,
  Settings,
  UserRound,
  X,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { isEstimate, useApp } from "@/app-context";
import { ErrorNote, useFocusHeading } from "@/components/common";
import { canCheck, canPrepare } from "@/components/only-checkup";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useI18n, type MessageKey } from "@/i18n";
import type { Language } from "@/lib/api";
import {
  checkupPath, documentsPath, exportPath, figuresPath, filedPath, formsPath, identityPath, Link, questionsPath, statesPath, type Route,
} from "@/lib/router";
import { cn } from "@/lib/utils";

type Item = { to: string; page: Route["page"]; text: MessageKey; icon: LucideIcon };
const ITEMS: Item[] = [
  { to: "/", page: "home", text: "nav.home", icon: House },
  { to: "/returns", page: "returns", text: "nav.returns", icon: Files },
  { to: "/documents", page: "documents", text: "nav.documents", icon: FileText },
  { to: "/identity", page: "identity", text: "nav.identity", icon: UserRound },
  { to: "/calculation", page: "calculation", text: "nav.calculation", icon: Calculator },
  { to: "/history", page: "history", text: "nav.history", icon: History },
  { to: "/settings", page: "settings", text: "nav.settings", icon: Settings },
];

const paperItems = (id: string, estimate = false): Item[] => [
  { to: formsPath(id), page: "forms", text: "nav.forms", icon: FileStack },
  estimate
    ? { to: exportPath(id), page: "export", text: "nav.export.estimate", icon: Download }
    : { to: exportPath(id), page: "export", text: "nav.export", icon: Printer },
];
const filedItem = (id: string): Item => ({ to: filedPath(id), page: "filed", text: "checkup.part.filed", icon: FileCheck });
/** What a checkup has in place of Calculation while the menu is inside it. */
const checkupItems = (id: string): Item[] => [
  { to: questionsPath(id), page: "questions", text: "checkup.part.questions", icon: MessageCircleQuestion },
  { to: checkupPath(id), page: "checkup", text: "checkup.part.results", icon: ListChecks },
  ...paperItems(id),
];
/** And what a new return has there. */
const newItems = (id: string, estimate: boolean): Item[] => [
  { to: questionsPath(id), page: "questions", text: "checkup.part.questions", icon: MessageCircleQuestion },
  { to: figuresPath(id), page: "figures", text: "nav.calculation", icon: Calculator },
  { to: statesPath(id), page: "states", text: "nav.states", icon: Landmark },
  ...paperItems(id, estimate),
];

/** The same drawing as icon.svg, inline: the "has stopped" screen cannot load a file. */
function Logo() {
  return (
    <svg viewBox="0 0 32 32" width={28} height={28} aria-hidden="true" fill="none" strokeWidth="2.6" strokeLinecap="round">
      <rect width="32" height="32" rx="8" fill="#0b5d57" />
      <path d="M9 10h14M9 16h8M9 22h5" stroke="#fff" />
      <path d="M18 21.5l2.6 2.6L25 19" stroke="#9fe0d4" strokeLinejoin="round" />
    </svg>
  );
}

export function Brand() {
  const { t } = useI18n();
  return (
    <span className="flex items-center gap-2.5 text-lead font-semibold tracking-tight">
      <Logo />
      {t("app.name")}
    </span>
  );
}

function NavList({ route, onPick }: { route: Route; onPick?: () => void }) {
  const { t } = useI18n();
  const { app, returns } = useApp();
  // Inside a return the menu stays with it: Identity and Documents are that return's, and a checkup has its own parts.
  const id = "id" in route ? route.id : undefined;
  const inside: Partial<Record<Route["page"], Route["page"]>> = { return: "returns", interview: "identity", papers: "documents", amend: "checkup",
    report: "checkup", paper: "forms", steps: "export" };
  const current = inside[route.page] ?? route.page;
  const own = (page: Route["page"], to: string) =>
    id === undefined ? to : page === "identity" ? identityPath(id) : page === "documents" ? documentsPath(id) : to;
  const row = returns.rows?.find((r) => r.id === id);
  const parts = row && (canCheck(app, row) ? checkupItems(row.id) : canPrepare(app, row) ? newItems(row.id, isEstimate(app, row)) : undefined);
  const checkup = row && canCheck(app, row);
  // In a checkup the return that was sent comes first, as on its overview.
  const items = ITEMS.flatMap((item) => (item.page === "calculation" && parts ? parts : checkup && item.page === "documents" ? [filedItem(row.id), item] : [item]));
  return (
    <nav aria-label={t("nav.label")}>
      <ul className="space-y-0.5">
        {items.map(({ to, page, text, icon: Icon }) => (
          <li key={page}>
            <Link
              to={own(page, to)}
              onClick={onPick}
              aria-current={current === page ? (id === undefined ? "page" : "true") : undefined}
              className={cn(
                "flex min-h-11 items-center gap-3 rounded-lg px-3 text-small hover:bg-sunken",
                current === page ? "bg-accent-soft font-semibold text-accent hover:bg-accent-soft" : "text-ink",
              )}
            >
              <Icon aria-hidden="true" className={cn("size-[1.125rem] shrink-0", current !== page && "text-muted")} />
              <span className="flex-1">{t(text)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function LanguageSwitch({ onPick }: { onPick: (language: Language) => void }) {
  const { t, language } = useI18n();
  return (
    <div role="group" aria-label={t("lang.label")} className="inline-flex rounded-lg border border-field p-0.5">
      {(["zh", "en"] as Language[]).map((code) => (
        <button
          key={code}
          type="button"
          lang={code === "zh" ? "zh-CN" : "en"}
          aria-pressed={language === code}
          onClick={() => onPick(code)}
          className={cn(
            "min-h-9 rounded-md px-3 text-fine font-medium",
            language === code ? "bg-accent text-on-accent" : "text-muted hover:text-ink",
          )}
        >
          {t(`lang.${code}`)}
        </button>
      ))}
    </div>
  );
}

export function Shell({ route, place, children }: { route: Route; place: string; children: ReactNode }) {
  const { t } = useI18n();
  const { setChoice, returns, reloadReturns } = useApp();
  // Inside a return the menu depends on what kind it is, and not every page reads the list.
  const unknown = "id" in route && returns.rows === undefined;
  useEffect(() => {
    if (unknown) void reloadReturns();
  }, [unknown, reloadReturns]);
  const [menu, setMenu] = useState(false);
  const [languageError, setLanguageError] = useState<unknown>();
  const pickLanguage = (language: Language) => {
    setLanguageError(undefined);
    setChoice(language).catch(setLanguageError);
  };
  const main = useRef<HTMLElement>(null);
  // Close first, so the closing dialog hands focus back before the new heading takes it.
  useEffect(() => {
    setMenu(false);
    setLanguageError(undefined);
  }, [place]);
  useFocusHeading(place);

  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[16.5rem_minmax(0,1fr)]">
      <button
        type="button"
        onClick={() => main.current?.focus()}
        className="sr-only z-20 rounded-lg bg-accent px-4 py-2 text-on-accent focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:px-4 focus:py-2"
      >
        {t("app.skip")}
      </button>

      <aside className="hidden border-r border-line bg-surface lg:block">
        <div className="sticky top-0 flex h-dvh flex-col gap-6 overflow-y-auto px-4 py-6">
          <div className="px-3">
            <Brand />
          </div>
          <NavList route={route} />
          <div className="mt-auto px-3">
            <LanguageSwitch onPick={pickLanguage} />
          </div>
        </div>
      </aside>

      <header className="flex items-center justify-between gap-3 border-b border-line bg-surface px-4 py-2 lg:hidden">
        <Brand />
        <div className="flex items-center gap-2">
          <LanguageSwitch onPick={pickLanguage} />
          <Button variant="ghost" size="icon" aria-label={t("nav.open")} aria-haspopup="dialog" onClick={() => setMenu(true)}>
            <Menu aria-hidden="true" className="size-5!" />
          </Button>
        </div>
      </header>
      <Dialog open={menu} onClose={() => setMenu(false)} side="left" label={t("nav.label")}>
        <div className="flex flex-col gap-4 p-4">
          <div className="flex items-center justify-between pl-3">
            <Brand />
            <Button variant="ghost" size="icon" aria-label={t("nav.close")} onClick={() => setMenu(false)}>
              <X aria-hidden="true" className="size-5!" />
            </Button>
          </div>
          <NavList route={route} onPick={() => setMenu(false)} />
        </div>
      </Dialog>

      <div className="flex min-w-0 flex-col">
        <main ref={main} tabIndex={-1} className="mx-auto w-full max-w-[60rem] flex-1 px-4 py-8 outline-none sm:px-8 lg:py-12">
          {languageError !== undefined && (
            <div className="mb-6">
              <ErrorNote error={languageError} title={t("lang.not_saved")} />
            </div>
          )}
          {children}
        </main>
        <footer className="mx-auto flex w-full max-w-[60rem] flex-wrap items-center gap-x-6 gap-y-1 px-4 pb-8 text-fine text-muted sm:px-8">
          <span className="flex items-center gap-1.5">
            <Lock aria-hidden="true" className="size-3.5" />
            {t("app.local")}
          </span>
          <span>{t("app.not_advice")}</span>
        </footer>
      </div>
    </div>
  );
}

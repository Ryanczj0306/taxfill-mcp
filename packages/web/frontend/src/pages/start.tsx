import type { ReactNode } from "react";
import { ErrorNote, PageHeader } from "@/components/common";
import { Brand, LanguageSwitch } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import type { Language } from "@/lib/api";
import type { Boot } from "@/lib/session";
import { inShell } from "@/shell";

function Frame({ onLanguage, children }: { onLanguage?: (language: Language) => void; children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-[36rem] flex-col px-5 py-8 sm:justify-center">
      <header className="mb-10 flex flex-wrap items-center justify-between gap-3">
        <Brand />
        {onLanguage && <LanguageSwitch onPick={onLanguage} />}
      </header>
      <main>{children}</main>
    </div>
  );
}

function Command() {
  const { t } = useI18n();
  return <code className="my-2 block w-fit rounded-lg bg-sunken px-4 py-2.5 font-mono text-small">{t("start.command")}</code>;
}

export function StartingScreen() {
  const { t } = useI18n();
  return (
    <Frame>
      <p role="status" className="text-lead text-muted">
        {t("start.loading")}
      </p>
    </Frame>
  );
}

/** Without a session nothing can be saved, so a language picked here lasts until the page is reloaded. */
export function LostScreen({
  boot,
  onRetry,
  onLanguage,
}: {
  boot: Exclude<Boot, { state: "ready" }>;
  onRetry: () => void;
  onLanguage: (language: Language) => void;
}) {
  const { t } = useI18n();
  // Whoever opened an app has no terminal.
  if (inShell() && boot.state !== "failed")
    return (
      <Frame onLanguage={onLanguage}>
        <PageHeader title={t("start.app.title")} intro={t("start.app.body")} />
        <Button variant="outline" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      </Frame>
    );
  if (boot.state === "no-session")
    return (
      <Frame onLanguage={onLanguage}>
        <PageHeader title={t("start.no_session.title")} intro={t("start.no_session.body")} />
        <ol className="list-decimal space-y-3 pl-5 marker:text-muted">
          <li>{t("start.no_session.step1")}</li>
          <li>
            {t("start.no_session.step2")}
            <Command />
          </li>
          <li>{t("start.no_session.step3")}</li>
        </ol>
      </Frame>
    );
  if (boot.state === "stopped")
    return (
      <Frame onLanguage={onLanguage}>
        <PageHeader title={t("start.stopped.title")} intro={t("start.stopped.body")} />
        <p>{t("start.stopped.again")}</p>
        <Command />
        <Button variant="outline" className="mt-6" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      </Frame>
    );
  return (
    <Frame onLanguage={onLanguage}>
      <PageHeader title={t("start.failed.title")} />
      <ErrorNote error={boot.error} onRetry={onRetry} />
    </Frame>
  );
}

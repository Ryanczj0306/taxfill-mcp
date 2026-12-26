import { useId, useState, type ReactNode } from "react";
import { useApp, useReturns } from "@/app-context";
import { ErrorNote, LoadingText, PageHeader } from "@/components/common";
import { DeleteAllDialog } from "@/components/return-dialogs";
import { ReturnList, ReturnListSkeleton } from "@/components/return-list";
import { Button } from "@/components/ui/button";
import { Card, CardTitle } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import { api, type Language } from "@/lib/api";
import { readTheme, saveTheme, type Theme } from "@/lib/theme";
import { inShell } from "@/shell";

function Choices<V extends string>({
  legend,
  value,
  options,
  onPick,
}: {
  legend: string;
  value: V;
  options: { value: V; text: string; lang?: string }[];
  onPick: (value: V) => void;
}) {
  const name = useId();
  return (
    <fieldset>
      <legend className="mb-3 text-heading font-semibold">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="flex min-h-11 items-center gap-2.5 rounded-lg border border-field px-4 text-small has-checked:border-accent has-checked:bg-accent-soft"
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              onChange={() => onPick(option.value)}
              className="size-4 accent-accent"
            />
            <span lang={option.lang}>{option.text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="space-y-3">
      <CardTitle>{title}</CardTitle>
      {children}
    </Card>
  );
}

const focusIt = (node: HTMLElement | null) => node?.focus({ preventScroll: true });

/** Licenses, in the English in which they hold. Asked for only by who wants to read them. */
function Notices() {
  const { t } = useI18n();
  const [text, setText] = useState<string>();
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const load = async () => {
    setBusy(true);
    setError(undefined);
    try {
      setText(await api.notices());
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Section title={t("settings.notices")}>
      <p>{t("settings.notices.body")}</p>
      {error !== undefined && <ErrorNote error={error} />}
      {text === undefined ? (
        <Button variant="outline" aria-disabled={busy} onClick={() => !busy && void load()}>
          {t("settings.notices.show")}
        </Button>
      ) : (
        <pre
          lang="en"
          role="region"
          aria-label={t("settings.notices")}
          tabIndex={0}
          ref={focusIt}
          className="max-h-96 overflow-y-auto rounded-lg bg-sunken px-4 py-3 font-mono text-fine wrap-anywhere whitespace-pre-wrap"
        >
          {text}
        </pre>
      )}
    </Section>
  );
}

export function SettingsPage() {
  const { t } = useI18n();
  const { app, choice, setChoice, announce } = useApp();
  const { rows, error, reload } = useReturns();
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [deletingAll, setDeletingAll] = useState(false);
  const [saveError, setSaveError] = useState<unknown>();

  const pickLanguage = async (next: Language | "auto") => {
    setSaveError(undefined);
    try {
      await setChoice(next === "auto" ? null : next);
    } catch (caught) {
      setSaveError(caught);
    }
  };
  const pickTheme = (next: Theme) => {
    setTheme(next);
    saveTheme(next);
    announce(t("settings.saved"));
  };

  return (
    <>
      <PageHeader title={t("settings.title")} />
      <div className="space-y-4">
        <Card>
          <Choices<Language | "auto">
            legend={t("settings.language")}
            value={choice ?? "auto"}
            onPick={(value) => void pickLanguage(value)}
            options={[
              { value: "auto", text: t(inShell() ? "settings.theme.system" : "settings.language.auto") },
              { value: "zh", text: t("lang.zh"), lang: "zh-CN" },
              { value: "en", text: t("lang.en"), lang: "en" },
            ]}
          />
          {saveError !== undefined && (
            <div className="mt-4">
              <ErrorNote error={saveError} />
            </div>
          )}
        </Card>
        <Card>
          <Choices<Theme>
            legend={t("settings.theme")}
            value={theme}
            onPick={pickTheme}
            options={[
              { value: "system", text: t("settings.theme.system") },
              { value: "light", text: t("settings.theme.light") },
              { value: "dark", text: t("settings.theme.dark") },
            ]}
          />
        </Card>
        <Section title={t("settings.data")}>
          <p>{t("settings.data.body")}</p>
          <p>
            <code className="block rounded-lg bg-sunken px-4 py-3 text-small break-all">{app.workspace}</code>
          </p>
          <p className="text-small text-muted">{t("settings.data.note")}</p>
        </Section>
        <Section title={t("settings.delete")}>
          <p>{t("settings.delete.body")}</p>
          {rows ? (
            <>
              <ReturnList rows={rows} canDelete />
              {rows.length === 0 && <p className="text-small text-muted">{t("settings.delete.empty")}</p>}
            </>
          ) : error !== undefined ? (
            <ErrorNote error={error} title={t("returns.load_failed")} onRetry={() => void reload()} />
          ) : (
            <>
              <LoadingText />
              <ReturnListSkeleton />
            </>
          )}
          <Button variant="danger-ghost" onClick={() => setDeletingAll(true)}>
            {t("settings.delete.all")}
          </Button>
          <DeleteAllDialog open={deletingAll} onClose={() => setDeletingAll(false)} />
        </Section>
        <Notices />
        <p className="text-fine text-muted">{t("settings.version", { version: app.version })}</p>
      </div>
    </>
  );
}

import { FileCheck } from "lucide-react";
import { useEffect, type Ref } from "react";
import { ArrowText, BulletList } from "@/components/common";
import type { Words } from "@/components/checkup/words";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useI18n } from "@/i18n";
import { isFiling, lacks8938, type ExportedFile, type FormsView } from "@/lib/forms";
import { Link, stepsPath } from "@/lib/router";
import { forgetSaved, inShell, showFile, useSaved } from "@/shell";
import { detailWhose } from "./details";
import { HandEntry, handKey, sheetName, statementNames } from "./hand";
import { firstOpen, tooEarly } from "./open";
import { leftEmpty, type Typed, type Where } from "./typed";

export type Made = ExportedFile & { url: string; view: FormsView; typed: Typed; where: Where };

/** Hands the file to the browser, which puts it where its downloads go. */
export function save({ url, name }: Pick<Made, "url" | "name">) {
  forgetSaved();
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
}

/** In the app the file has its place only when the app says so. */
function InDownloads() {
  const { t } = useI18n();
  const name = useSaved();
  return (
    <>
      <p role="status" className="wrap-anywhere">
        {name === undefined ? t("export.done.saving") : name === "" ? t("export.done.not_saved") : t("export.done.saved", { name })}
      </p>
      {name && (
        <Button variant="outline" onClick={showFile}>
          {t("export.done.show")}
        </Button>
      )}
    </>
  );
}

/** Where the file is, what is in it, and what is left for the pen. */
export function Done({ words, made, stale, heading }: { words: Words; made: Made; stale: boolean; heading: Ref<HTMLHeadingElement> }) {
  const { t } = words;
  const { view, typed, where, stamp } = made;
  // The file is in the memory of the page as long as it can be saved again.
  useEffect(() => () => URL.revokeObjectURL(made.url), [made.url]);
  const filing = isFiling(view.goal);
  const draft = filing && stamp.length > 0;
  const toSign = filing && !draft; // nobody is told to complete or sign a page that says DO NOT FILE
  const missing = toSign && lacks8938(view);
  const pages = (count: number) => (count === 1 ? t("export.done.pages_one") : t("export.done.pages", { count }));
  const empty = toSign ? leftEmpty(view.blanks, typed, where) : [];
  const entries = toSign ? view.by_hand : [];
  const next = draft
    ? (firstOpen(words, view.goal, stamp) ?? tooEarly(words, view.goal))
    : view.goal !== "compare" && { to: stepsPath(words.id, filing ? view.goal : undefined), text: t(filing ? "export.done.steps" : "steps.title.estimate") };
  return (
    <Card className="space-y-5 border-accent">
      <div className="space-y-2">
        <h2 ref={heading} tabIndex={-1} className="flex items-center gap-2 text-heading font-semibold outline-none">
          <FileCheck aria-hidden="true" className="size-6 shrink-0 text-accent" />
          {t(draft ? "export.done.title_draft" : missing ? "export.done.title_8938" : "export.done.title")}
        </h2>
        {missing && <p className="font-medium">{t("export.done.missing_8938")}</p>}
        {inShell() ? <InDownloads /> : <p className="wrap-anywhere">{t("export.done.where", { name: made.name })}</p>}
        {Object.values(typed).some((value) => value.trim()) && <p>{t("export.done.private")}</p>}
        {stale && <p className="font-medium">{t("export.done.stale")}</p>}
        <Button variant="outline" onClick={() => save(made)}>
          {t("export.done.again")}
        </Button>
      </div>
      <div>
        <h3 className="mb-2 font-semibold">{t("export.done.contents")}</h3>
        <BulletList
          items={[
            ...view.sheets.map((sheet) => t("answer.pair", { name: sheetName(words, view, sheet.key), value: pages(sheet.pages) })),
            ...statementNames(words, view.statements.map(({ code }) => code)).map((name) => t("export.done.statement", { name })),
          ]}
        />
      </div>
      {empty.length + entries.length > 0 && (
        <div>
          <h3 className="mb-2 font-semibold">{t("export.done.hand")}</h3>
          <ul className="space-y-3">
            {empty.map(({ sheet, page, names }) => (
              <li key={`${sheet} ${page}`} className="border-l-2 border-line pl-4">
                <p className="text-small text-muted">{t("export.place", { form: sheetName(words, view, sheet), page })}</p>
                <p>{t("export.done.empty", { details: names.map((name) => detailWhose(t, view.names, name)).join(t("answer.separator")) })}</p>
              </li>
            ))}
            {entries.map((entry) => (
              <li key={handKey(entry)} className="border-l-2 border-line pl-4">
                <HandEntry words={words} entry={entry} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {filing && <p>{t(draft ? "export.done.look_draft" : "export.done.look")}</p>}
      {next && (
        <Button asChild>
          <Link to={next.to}>
            <ArrowText>{next.text}</ArrowText>
          </Link>
        </Button>
      )}
    </Card>
  );
}

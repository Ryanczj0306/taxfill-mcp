import type { ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import type { Exported } from "@/lib/forms";

/** The file that a person may have printed already no longer says what the return says. Nothing while it does. */
export function OldFile({ words, exported, children }: { words: Words; exported: Exported | null; /** The way to a new one, where this page does not make it. */ children?: ReactNode }) {
  const { t } = words;
  if (!exported?.outdated) return null;
  return (
    <Alert>
      <p className="font-semibold">{t("export.old.title", { date: words.day(exported.at) })}</p>
      <p>{words.sentences([t("export.old.body"), t("export.old.again")])}</p>
      <p>{t("export.old.sent")}</p>
      <div className="screen-only">{children}</div>
    </Alert>
  );
}

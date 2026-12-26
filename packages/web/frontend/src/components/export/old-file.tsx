import type { ReactNode } from "react";
import type { Words } from "@/components/checkup/words";
import { Alert } from "@/components/ui/alert";
import { isFiling, type Exported, type Goal } from "@/lib/forms";

/** The file that a person may have printed already no longer says what the return says. Nothing while it does. */
export function OldFile({ words, exported, goal, stuck = false, children }: {
  words: Words;
  exported: Exported | null;
  goal: Goal;
  /** There are no figures, so there is no new one yet. The page says why. */
  stuck?: boolean;
  /** The way to a new one, where this page does not make it. */
  children?: ReactNode;
}) {
  const { t } = words;
  if (!exported?.outdated || !isFiling(goal)) return null;
  return (
    <Alert>
      <p className="font-semibold">{t("export.old.title", { date: words.day(exported.at) })}</p>
      <p>{words.sentences([t("export.old.body"), ...(stuck ? [] : [t("export.old.again")])])}</p>
      <p>{t(goal === "amend" ? "export.old.sent.amend" : "export.old.sent")}</p>
      <div className="screen-only">{children}</div>
    </Alert>
  );
}

import type { GoTo, Words } from "@/components/checkup/words";
import type { Goal, StampReason } from "@/lib/forms";
import { backTo, exportPath, formsPath, paperPath, withBack } from "@/lib/router";

/** Where a person settles what keeps the stamp on every page. */
export function openLink({ t, id }: Words, goal: Goal, reason: StampReason): GoTo {
  if (reason === "question_open") return { to: withBack(paperPath(id, undefined, goal), backTo("export", goal)), text: t("export.go.questions") };
  if (reason === "by_hand_open") return { to: exportPath(id, goal), text: t("export.go.hand") };
  return { to: formsPath(id, undefined, goal), text: t("export.go.forms") };
}
/** The first of what is open, in the order in which it is settled. */
export function firstOpen(words: Words, goal: Goal, stamp: StampReason[]): GoTo | undefined {
  const reason = (["check_failed", "not_checked", "question_open", "by_hand_open"] as const).find((one) => stamp.includes(one));
  return reason && openLink(words, goal, reason);
}

import type { GoTo, Words } from "@/components/checkup/words";
import type { Goal, StampReason } from "@/lib/forms";
import { backTo, exportPath, formsPath, paperPath, stepsPath, withBack } from "@/lib/router";

/** Where a person settles what keeps the stamp on every page. */
export function openLink({ t, id }: Words, goal: Goal, reason: StampReason): GoTo {
  if (reason === "question_open") return { to: withBack(paperPath(id, undefined, goal), backTo("export", goal)), text: t("export.go.questions") };
  if (reason === "by_hand_open") return { to: exportPath(id, goal), text: t("export.go.hand") };
  return { to: formsPath(id, undefined, goal), text: t("export.go.forms") };
}
/** Nothing settles this one but time. The steps say until when, and what keeps the time until then. */
export const tooEarly = ({ t, id }: Words, goal: Goal): GoTo => ({ to: stepsPath(id, goal), text: t("return.next.too_early.action") });
/** The first of what is open, in the order in which it is settled. */
export function firstOpen(words: Words, goal: Goal, stamp: StampReason[]): GoTo | undefined {
  const reason = (["check_failed", "not_checked", "question_open", "by_hand_open"] as const).find((one) => stamp.includes(one));
  return reason && openLink(words, goal, reason);
}

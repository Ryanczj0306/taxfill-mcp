import { Circle, CircleCheck, CornerDownRight, Hourglass, RefreshCw, TriangleAlert } from "lucide-react";
import { useI18n } from "@/i18n";
import type { CheckState } from "@/lib/forms";
import { cn } from "@/lib/utils";

const MARK = { open: Circle, checked: CircleCheck, changed: RefreshCw, follows: CornerDownRight, waits: Hourglass, failed: TriangleAlert };

/** What is known about a place: a mark and words, never a colour alone. */
export function StateMark({ state, text, className }: { state: CheckState; text?: string; className?: string }) {
  const { t } = useI18n();
  const Mark = MARK[state];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-fine", state === "failed" ? "font-medium text-danger" : state === "open" || state === "changed" ? "font-medium text-accent" : "text-muted", className)}>
      <Mark aria-hidden="true" className="size-4 shrink-0" />
      {text ?? t(`cell_state.${state}`)}
    </span>
  );
}

import { useEffect, useRef, type RefObject } from "react";
import type { Question } from "@/lib/api";

export type EditorProps<Draft> = {
  question: Question;
  draft: Draft;
  /** `now` saves at once, for a pick; typing waits for a pause. */
  onChange: (draft: Draft, now?: boolean) => void;
  /** Unfinished rows are pointed out only once the person tries to go on. */
  showProblems: boolean;
  year: number;
  labelledBy: string;
};

/** After a suggestion fills in dates its button is gone, so focus goes to a date of the same row. */
export function focusDate(area: RefObject<HTMLElement | null>, row: number, which: "first" | "last" = "first") {
  setTimeout(() => {
    const dates = area.current?.querySelectorAll<HTMLElement>(`[data-row="${row}"] input[type="date"]`) ?? [];
    dates[which === "first" ? 0 : dates.length - 1]?.focus();
  });
}

/** Focus for editable lists: the first control of a new row, or the add button after a row is removed (-1). */
export function useNewRow(area: RefObject<HTMLElement | null>, count: number): (at: number) => void {
  const wanted = useRef<number>(undefined);
  useEffect(() => {
    if (wanted.current === undefined) return;
    const row = wanted.current;
    wanted.current = undefined;
    const target =
      row < 0
        ? (area.current?.querySelector<HTMLElement>("[data-add]") ?? area.current?.querySelector<HTMLElement>("button"))
        : area.current?.querySelector<HTMLElement>(`[data-row="${row}"] :is(select, input)`);
    target?.focus();
  }, [area, count]);
  return (at) => {
    wanted.current = at;
  };
}

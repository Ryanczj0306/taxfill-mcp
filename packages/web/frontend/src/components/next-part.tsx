import { useEffect, useState } from "react";
import { useIsCheckup } from "@/components/only-checkup";
import type { MessageKey } from "@/i18n";
import { api } from "@/lib/api";
import { openStep } from "@/lib/interview";
import { afterSaving } from "@/lib/return-questions";
import { documentsPath, filedPath, identityPath, questionsPath } from "@/lib/router";

const loadInterview = afterSaving(api.interview);
type Part = "filed" | "documents" | "identity" | "questions";
export type NextPart = { to: string; part: MessageKey };

/** Where a page of a checkup leads on to: the first other part that still lacks something, in the order the parts stand on
 *  the overview, and after them what the calculator asks. Nothing for another kind of return, and before it is known.
 *  A part that cannot be read counts as done: its own page says what is wrong. */
export function useNextPart(id: string, here: Exclude<Part, "questions">): NextPart | undefined {
  const checkup = useIsCheckup(id);
  const [next, setNext] = useState<NextPart>();
  useEffect(() => {
    setNext(undefined);
    if (!checkup) return;
    let current = true;
    const lacks: [Exclude<Part, "questions">, () => Promise<boolean>][] = [
      ["filed", async () => !(await api.filed(id)).filed],
      ["documents", async () => (await api.documents(id)).documents.length === 0],
      ["identity", async () => openStep(await loadInterview(id)) !== undefined],
    ];
    void Promise.all(lacks.map(async ([part, open]) => (part !== here && (await open().catch(() => false)) ? part : undefined))).then((parts) => {
      if (current) setNext(nextPart(id, parts.find((part) => part !== undefined) ?? "questions"));
    });
    return () => {
      current = false;
    };
  }, [id, here, checkup]);
  return next;
}
const nextPart = (id: string, part: Part): NextPart => ({
  filed: { to: filedPath(id), part: "checkup.part.filed" as const },
  documents: { to: documentsPath(id), part: "nav.documents" as const },
  identity: { to: identityPath(id), part: "nav.identity" as const },
  questions: { to: questionsPath(id), part: "checkup.part.questions" as const },
})[part];

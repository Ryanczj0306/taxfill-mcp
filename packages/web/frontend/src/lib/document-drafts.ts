import type { Owner } from "@/lib/api";
import { draftBox } from "@/lib/drafts";

export type FormDraft = { owner: Owner | ""; payer: string; boxes: Record<string, string | boolean> };

// By a document's id, or `new/<kind>` for one that was never saved.
const drafts = draftBox<FormDraft>();
export const newDraft = (kind: string) => `new/${kind}`;
export const { get: draftOf, keep: keepDraft, drop: dropDraft, in: draftsIn } = drafts;

import type { Owner } from "@/lib/api";

export type FormDraft = { owner: Owner | ""; payer: string; boxes: Record<string, string | boolean> };

// A form half copied from paper survives a look at another page, like the answers do. Only this tab has it, so closing
// the tab asks first, from any page.
const drafts = new Map<string, FormDraft>();
const warn = (event: BeforeUnloadEvent) => event.preventDefault();
const watch = () =>
  drafts.size > 0 ? window.addEventListener("beforeunload", warn) : window.removeEventListener("beforeunload", warn);

/** `doc` is a document's id, or `new/<kind>` for one that was never saved. */
const slot = (id: string, doc: string) => `${id}/${doc}`;
export const newDraft = (kind: string) => `new/${kind}`;
export const draftOf = (id: string, doc: string) => drafts.get(slot(id, doc));
export function keepDraft(id: string, doc: string, draft: FormDraft) {
  drafts.set(slot(id, doc), draft);
  watch();
}
export function dropDraft(id: string, doc: string) {
  drafts.delete(slot(id, doc));
  watch();
}
/** One return's unsaved documents, by `doc`. */
export const draftsIn = (id: string): string[] =>
  [...drafts.keys()].flatMap((key) => (key.startsWith(`${id}/`) ? [key.slice(id.length + 1)] : []));
export function forgetDocumentDrafts(id?: string) {
  if (id === undefined) drafts.clear();
  else for (const doc of draftsIn(id)) drafts.delete(slot(id, doc));
  watch();
}

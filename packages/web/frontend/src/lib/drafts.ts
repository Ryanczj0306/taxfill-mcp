// What is typed and not yet saved with a button survives a look at another page. Only this tab has it, so closing the
// tab asks first, from any page. A key is `<return id>/<what>`.
const boxes: Map<string, unknown>[] = [];
const warn = (event: BeforeUnloadEvent) => event.preventDefault();
const watch = () =>
  boxes.some((box) => box.size > 0)
    ? window.addEventListener("beforeunload", warn)
    : window.removeEventListener("beforeunload", warn);

export function draftBox<T>() {
  const drafts = new Map<string, T>();
  boxes.push(drafts);
  return {
    get: (id: string, what: string): T | undefined => drafts.get(`${id}/${what}`),
    keep(id: string, what: string, draft: T) {
      drafts.set(`${id}/${what}`, draft);
      watch();
    },
    drop(id: string, what: string) {
      drafts.delete(`${id}/${what}`);
      watch();
    },
    /** One return's drafts, by `what`. */
    in: (id: string): string[] => [...drafts.keys()].flatMap((key) => (key.startsWith(`${id}/`) ? [key.slice(id.length + 1)] : [])),
  };
}

/** One return's drafts of every kind, or all of them. */
export function forgetDrafts(id?: string) {
  for (const box of boxes)
    for (const key of [...box.keys()]) if (id === undefined || key.startsWith(`${id}/`)) box.delete(key);
  watch();
}

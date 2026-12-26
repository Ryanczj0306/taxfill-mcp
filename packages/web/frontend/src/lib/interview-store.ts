import { useEffect, useSyncExternalStore } from "react";
import { toDraft, toValue } from "@/lib/answers";
import { api, ApiError, type Interview, type Question } from "@/lib/api";

export const keyOf = (q: { id: string; person: string }) => `${q.person}.${q.id}`;

/** One question of a list that is saved answer by answer. */
export type Asked = { id: string; person: string; state: "open" | "answered" | "unknown"; value: unknown };
type Change<Q extends Asked> = { question: string; person: Q["person"]; state: Op["state"]; value?: unknown; revision: string };
/** Where a list comes from, and how its controls hold an answer. */
export type Source<Q extends Asked, S extends { revision: string; questions: Q[] }> = {
  load: (id: string) => Promise<S>;
  save: (id: string, change: Change<Q>) => Promise<S>;
  toDraft: (question: Q) => unknown;
  /** The answer to send; null for one taken back; undefined while it cannot be read. */
  toValue: (question: Q, draft: unknown) => unknown;
};

type Op = { state: "answered" | "clear" | "unknown"; value?: unknown };
type Entry = {
  /** What is in the control, when it differs from what the server has. */
  draft?: unknown;
  /** The server has it. It stays as it was typed until the person leaves the field: "15" must not turn into "15.00" while
   *  "15000" is on its way. */
  saved?: boolean;
  /** The saved answer this draft started from: someone else changed it when a reload brings another one. */
  base?: string;
  problem?: ApiError;
  conflict?: boolean;
};
export type SheetState<S> = {
  /** The questions with their answers, as the server has them. */
  sheet?: S;
  /** They could not be loaded. */
  loadError?: unknown;
  /** An answer could not be saved, for a reason that is not about the answer. */
  saveError?: unknown;
  saving: boolean;
  /** Something typed waits to be sent, so the page must not say "saved". */
  pending: boolean;
  /** Something was saved since the page opened. */
  saved: boolean;
  entries: Record<string, Entry>;
};

const TYPING_PAUSE = 700;
const answerOf = (q: Asked | undefined) => JSON.stringify(q ? [q.state, q.value] : null);

/**
 * One return's questions: the server's copy, plus what the person has typed that is not saved yet. It outlives the
 * page, so half an answer is still there after a visit elsewhere. Saves go out one at a time, because each one changes
 * the revision the next must name.
 */
export class AnswerStore<Q extends Asked, S extends { revision: string; questions: Q[] }> {
  private state: SheetState<S> = { saving: false, pending: false, saved: false, entries: {} };
  private listeners = new Set<() => void>();
  private waiting = new Map<string, Op>();
  private timers = new Map<string, ReturnType<typeof setTimeout>>();
  private running: Promise<void> | undefined;
  /** The questions are on their way from the server. */
  private loading: Promise<void> | undefined;
  private stale = 0;
  /** The question in whose field the person is typing. */
  private typing: string | undefined;

  constructor(
    private readonly id: string,
    private readonly source: Source<Q, S>,
  ) {}

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  get = () => this.state;
  private set(change: Partial<SheetState<S>>) {
    this.state = { ...this.state, ...change, pending: this.waiting.size > 0 };
    for (const listener of this.listeners) listener();
  }
  private setEntry(key: string, change: Entry | undefined) {
    const { [key]: before, ...others } = this.state.entries;
    this.set({ entries: change === undefined ? others : { ...others, [key]: { ...before, ...change } } });
  }
  private question(key: string): Q | undefined {
    return this.state.sheet?.questions.find((q) => keyOf(q) === key);
  }

  /** Never beside a save or another load: what was asked for before a save and comes after it would put the old answers back
   *  on the page. */
  load = async () => {
    while (this.running || this.loading) await (this.running ?? this.loading);
    this.loading = this.fetch().finally(() => (this.loading = undefined));
    await this.loading;
  };
  private async fetch() {
    try {
      this.set({ sheet: await this.source.load(this.id), loadError: undefined });
    } catch (loadError) {
      this.set({ loadError });
    }
  }

  draftOf(question: Q): unknown {
    const entry = this.state.entries[keyOf(question)];
    return entry && "draft" in entry ? entry.draft : this.source.toDraft(question);
  }

  /** Something in the control is not saved. */
  isEditing(question: Q): boolean {
    const entry = this.state.entries[keyOf(question)];
    return entry !== undefined && "draft" in entry && !entry.saved;
  }
  isTyping = (key: string) => this.typing === key;

  /** Typed, but not yet something that can be saved. */
  isUnfinished(question: Q): boolean {
    return this.isEditing(question) && (this.source.toValue(question, this.draftOf(question)) === undefined || this.isEmptied(question));
  }
  /** An answered field that is empty now, with the person still in it: as a rule the new answer comes next, so the old one
   *  is not taken back before they leave. */
  private isEmptied(question: Q): boolean {
    const key = keyOf(question);
    const draft = this.state.entries[key]?.draft;
    return this.isTyping(key) && question.state === "answered" && typeof draft === "string" && this.source.toValue(question, draft) === null;
  }

  /** `now` for a pick; typing waits for a pause. */
  edit(question: Q, draft: unknown, now = false) {
    const key = keyOf(question);
    if (!this.isTyping(key)) this.leave();
    this.typing = now ? undefined : key;
    const entry = this.state.entries[key];
    this.unqueue(key);
    this.setEntry(key, { draft, saved: false, base: entry?.base ?? answerOf(question), problem: undefined });
    const value = this.source.toValue(question, draft);
    if (value === undefined || entry?.conflict || this.isEmptied(question)) return;
    const op: Op = value === null ? { state: "clear" } : { state: "answered", value };
    if (now) this.send(key, op);
    // Typed back to what is saved, or that written out ("15" as "15.00").
    else if (!this.running && question.state === "answered" && JSON.stringify(value) === JSON.stringify(question.value))
      this.setEntry(key, { saved: true });
    else this.wait(key, op);
  }

  /** The person left the field they were typing in. What is saved now shows as the server has it, and an emptied field
   *  takes its answer back: after a pause, so that nothing moves under the click that left it. */
  leave = () => {
    const key = this.typing;
    if (key === undefined) return;
    const question = this.question(key);
    const emptied = question !== undefined && !this.state.entries[key]?.conflict && this.isEmptied(question);
    this.typing = undefined;
    if (this.state.entries[key]?.saved) this.setEntry(key, undefined);
    else if (emptied) this.wait(key, { state: "clear" });
    else this.set({});
  };

  /** Questions whose typed answer is not saved and will not be by itself: unfinished, refused, in conflict, or kept back
   *  by a failed save. Until one is settled, the server's conclusion does not speak about what is on the page. */
  stuck(): Q[] {
    return (this.state.sheet?.questions ?? []).filter((q) => {
      const entry = this.state.entries[keyOf(q)];
      if (!entry || entry.saved) return false;
      return entry.conflict || entry.problem !== undefined || this.state.saveError !== undefined || this.isUnfinished(q);
    });
  }

  /** "I don't know", or back to not answered. */
  mark(question: Q, state: "unknown" | "clear") {
    const key = keyOf(question);
    this.leave();
    this.unqueue(key);
    this.setEntry(key, undefined);
    this.send(key, { state });
  }

  /** Someone else changed the same answer: keep what was typed here, or take theirs. */
  settle(question: Q, keep: "mine" | "theirs") {
    const key = keyOf(question);
    const draft = this.draftOf(question);
    this.setEntry(key, undefined);
    if (keep === "mine") this.edit(question, draft, true);
  }

  /** Save now whatever is waiting for a pause in typing. */
  flush = () => {
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.timers.clear();
    if (this.waiting.size > 0) this.run();
  };
  retry = () => {
    this.set({ saveError: undefined });
    this.run();
  };
  /** Resolves when nothing is on its way any more: what another page then asks the server for knows every saved answer. */
  settled = async () => {
    while (this.running) await this.running;
  };

  /** Questions whose typed answer is not saved: unfinished, refused or in conflict. */
  unsaved(): string[] {
    return Object.keys(this.state.entries).filter((key) => !this.state.entries[key]!.saved && this.question(key) !== undefined);
  }

  private unqueue(key: string) {
    clearTimeout(this.timers.get(key));
    this.timers.delete(key);
    this.waiting.delete(key);
  }
  private wait(key: string, op: Op) {
    this.waiting.set(key, op);
    this.timers.set(key, setTimeout(() => this.flush(), TYPING_PAUSE));
    this.set({});
  }
  private send(key: string, op: Op) {
    this.waiting.set(key, op);
    this.run();
  }
  private run() {
    this.running ??= this.drain().finally(() => {
      this.running = undefined;
      this.set({ saving: false });
      // Something was typed while the last answer came back.
      if (this.waiting.size > 0 && this.timers.size === 0 && this.state.saveError === undefined) this.run();
    });
  }

  private async drain() {
    this.set({ saving: true, saveError: undefined });
    await this.loading;
    for (let next = this.next(); next; next = this.next()) {
      const [key, op] = next;
      this.waiting.delete(key);
      const question = this.question(key);
      if (!question || !this.state.sheet) continue;
      const { draft: sent, base } = this.state.entries[key] ?? {};
      // A load has brought another answer than the one this began with: the person decides, as after a refusal.
      if (base !== undefined && base !== answerOf(question)) {
        this.setEntry(key, { conflict: true });
        continue;
      }
      try {
        const sheet = await this.source.save(this.id, {
          question: question.id,
          person: question.person,
          state: op.state,
          ...(op.state === "answered" && { value: op.value }),
          revision: this.state.sheet.revision,
        });
        this.stale = 0;
        this.set({ sheet, saved: true });
        const entry = this.state.entries[key];
        const same = entry?.draft === sent;
        if (entry && (!same || this.isTyping(key))) this.setEntry(key, { saved: same, base: answerOf(this.question(key)) });
        else this.setEntry(key, undefined);
      } catch (error) {
        if (!(await this.recover(key, op, error))) return;
      }
    }
  }
  private next(): [string, Op] | undefined {
    for (const entry of this.waiting) if (!this.timers.has(entry[0])) return entry;
    return undefined;
  }

  /** True when the other waiting answers can still be sent. */
  private async recover(key: string, op: Op, error: unknown): Promise<boolean> {
    const again = () => void (this.waiting.has(key) || this.waiting.set(key, op));
    if (error instanceof ApiError && error.code === "changed_elsewhere" && ++this.stale <= 5) {
      const base = this.state.entries[key]?.base ?? answerOf(this.question(key));
      try {
        this.set({ sheet: await this.source.load(this.id) });
      } catch (saveError) {
        again();
        this.set({ saveError });
        return false;
      }
      // Another answer moved, not this one: send it again. Otherwise the person decides.
      if (answerOf(this.question(key)) === base) again();
      else if (this.state.entries[key]) this.setEntry(key, { conflict: true });
      return true;
    }
    this.stale = 0;
    if (error instanceof ApiError && error.status === 422) {
      this.setEntry(key, { problem: error });
      return true;
    }
    again();
    this.set({ saveError: error });
    return false;
  }
}

export class InterviewStore extends AnswerStore<Question, Interview> {
  constructor(id: string) {
    super(id, { load: api.interview, save: api.saveAnswer, toDraft, toValue });
  }
}
export type InterviewState = SheetState<Interview>;

const stores = new Map<string, InterviewStore>();
export function interviewStore(id: string): InterviewStore {
  let store = stores.get(id);
  if (!store) stores.set(id, (store = new InterviewStore(id)));
  return store;
}
export const forgetInterviews = (id?: string) => (id === undefined ? stores.clear() : void stores.delete(id));

/** Loads the questions when the page opens, saves what is waiting when it closes. */
export function useStore<Q extends Asked, S extends { revision: string; questions: Q[] }>(store: AnswerStore<Q, S>): SheetState<S> {
  const state = useSyncExternalStore(store.subscribe, store.get);
  useEffect(() => {
    void store.load();
    const warn = (event: BeforeUnloadEvent) => {
      store.flush();
      if (store.unsaved().length > 0) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      store.leave();
      store.flush();
    };
  }, [store]);
  return state;
}
export function useInterview(id: string): InterviewState & { interview?: Interview; store: InterviewStore } {
  const store = interviewStore(id);
  const state = useStore(store);
  return { ...state, interview: state.sheet, store };
}

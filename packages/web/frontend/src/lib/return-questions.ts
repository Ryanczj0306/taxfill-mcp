import { api, type ReturnQuestion, type ReturnQuestions } from "@/lib/api";
import { AnswerStore, interviewStore } from "@/lib/interview-store";
import { printMoney, readMoney } from "@/lib/money";

/** A list to tick, or amounts beside a list: it is one answer, so it is sent with a button and not tick by tick. */
export type ItemsDraft = { picked: string[]; none: boolean; done: boolean };
export type AmountsDraft = { typed: Record<string, string>; done: boolean };

const record = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : {};

export function toDraft({ control, value }: ReturnQuestion): unknown {
  switch (control) {
    case "yes_no":
      return typeof value === "boolean" ? value : null;
    case "choice":
      return typeof value === "string" ? value : "";
    case "money":
      return typeof value === "string" ? printMoney(value) : "";
    case "items": {
      const picked = Array.isArray(value) ? (value as string[]) : [];
      return { picked, none: Array.isArray(value) && picked.length === 0, done: value !== null } satisfies ItemsDraft;
    }
    case "amounts":
      return {
        typed: Object.fromEntries(Object.entries(record(value)).map(([option, amount]) => [option, printMoney(String(amount))])),
        done: value !== null,
      } satisfies AmountsDraft;
  }
}

/** These amounts are paid or earned, never below zero. */
const positive = (typed: string) => {
  const amount = readMoney(typed);
  return amount?.startsWith("-") ? undefined : amount;
};
export const amountProblem = (typed: string) => positive(typed) === undefined;

/** The answer to send; null for one taken back; undefined while it is unfinished or cannot be read. */
export function toValue({ control }: ReturnQuestion, draft: unknown): unknown {
  switch (control) {
    case "yes_no":
      return draft;
    case "choice":
      return draft || null;
    case "money": {
      const amount = positive(draft as string);
      return amount === "" ? null : amount;
    }
    case "items": {
      const { picked, none, done } = draft as ItemsDraft;
      return done && (none || picked.length > 0) ? picked : undefined;
    }
    case "amounts": {
      const { typed, done } = draft as AmountsDraft;
      const amounts = Object.entries(typed).map(([option, text]) => [option, positive(text)] as const);
      if (!done || amounts.some(([, amount]) => amount === undefined)) return undefined;
      return Object.fromEntries(amounts.filter(([, amount]) => amount !== ""));
    }
  }
}

const stores = new Map<string, AnswerStore<ReturnQuestion, ReturnQuestions>>();
export function returnQuestionStore(id: string): AnswerStore<ReturnQuestion, ReturnQuestions> {
  let store = stores.get(id);
  if (!store)
    stores.set(id, (store = new AnswerStore(id, { load: afterInterview, save: api.saveReturnAnswer, toDraft, toValue })));
  return store;
}
/** What is asked depends on the questionnaire: an answer to it that is still on its way comes first. */
async function afterInterview(id: string): Promise<ReturnQuestions> {
  await interviewStore(id).settled();
  return api.returnQuestions(id);
}
/** The same for whatever is worked out from both. */
export function afterSaving<T>(load: (id: string) => Promise<T>) {
  return async (id: string): Promise<T> => {
    await Promise.all([interviewStore(id).settled(), returnQuestionStore(id).settled()]);
    return load(id);
  };
}
export const forgetReturnQuestions = (id?: string) => (id === undefined ? stores.clear() : void stores.delete(id));

/** What still waits for an answer: a choice the law only offers does not. */
export const openQuestions = (sheet: ReturnQuestions) => sheet.questions.filter((q) => q.needed && q.state === "open" || q.problem !== undefined);
/** "I don't know" where the calculation cannot do without the answer. */
export const unknownAnswers = (sheet: ReturnQuestions) =>
  sheet.questions.filter((q) =>
    sheet.problems.some((p) => p.code === "question_unknown" && p.params.question === q.id && (p.params.person ?? "taxpayer") === q.person),
  );
/** An election or a claim: both sides are explained, and nothing is chosen for anyone. */
export const isElection = (q: Pick<ReturnQuestion, "options">) => q.options.some((option) => option.startsWith("do_not_"));

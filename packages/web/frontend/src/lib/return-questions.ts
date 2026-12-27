import { api, type Interview, type ReturnQuestion, type InterestCredit, type ReturnQuestions, type ShareLot } from "@/lib/api";
import { isDay } from "@/lib/days";
import { isMarried } from "@/lib/interview";
import { AnswerStore, interviewStore, keyOf } from "@/lib/interview-store";
import { printMoney, readMoney, readNumber } from "@/lib/money";
import { paperSettled } from "@/lib/paper-questions";

/** A list to tick, or amounts beside a list: it is one answer, so it is sent as a whole and not tick by tick. `done`: with
 *  its button, or with the one that leads on. */
export type ItemsDraft = { picked: string[]; none: boolean; done: boolean };
export type AmountsDraft = { typed: Record<string, string>; done: boolean };
/** `none`: null while neither side is picked. */
export type LotsDraft = { none: boolean | null; rows: ShareLot[]; done: boolean };
export const EMPTY_LOT: ShareLot = { day: "", shares: "" };

/** Interest day by day. A year without any is typed in the entry, so there is no "none" here. */
export type CreditsDraft = { rows: InterestCredit[]; done: boolean };
export const EMPTY_CREDIT: InterestCredit = { day: "", amount: "" };

const record = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : {};

export function toDraft({ control, value }: ReturnQuestion): unknown {
  switch (control) {
    case "yes_no":
      return typeof value === "boolean" ? value : null;
    case "choice":
    case "country":
    case "date":
      return typeof value === "string" ? value : "";
    case "money":
      return typeof value === "string" ? printMoney(value) : "";
    case "number":
      return typeof value === "string" ? value : "";
    case "lots": {
      const rows = Array.isArray(value) ? (value as ShareLot[]) : [];
      return { none: Array.isArray(value) ? rows.length === 0 : null, rows, done: value !== null } satisfies LotsDraft;
    }
    case "credits": {
      const rows = Array.isArray(value) ? (value as InterestCredit[]) : [];
      return { rows: rows.length > 0 ? rows.map(({ day, amount }) => ({ day, amount: printMoney(amount) })) : [EMPTY_CREDIT], done: value !== null } satisfies CreditsDraft;
    }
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

/** What is wrong with one day of shares. One day has one number: the calculator compares it with what was said for other sales. */
export function lotProblem({ first, last }: Pick<ReturnQuestion, "first" | "last">, { day, shares }: ShareLot, before: ShareLot[]) {
  if (!isDay(day)) return "day";
  if ((first && day < first) || (last && day > last)) return "outside";
  if (before.some((lot) => lot.day === day)) return "twice";
  const number = readNumber(shares);
  if (!number) return "shares";
  return Number(number) === 0 ? "zero" : undefined;
}

/** What is wrong with one day of interest. */
export function creditProblem({ first, last }: Pick<ReturnQuestion, "first" | "last">, { day, amount }: InterestCredit) {
  if (!isDay(day)) return "day";
  if ((first && day < first) || (last && day > last)) return "outside";
  const money = positive(amount);
  if (!money) return "amount";
  return Number(money) === 0 ? "zero" : undefined;
}
/** What the days add up to, as "12450.00"; undefined while an amount cannot be read. */
export function sumOfCredits(rows: InterestCredit[]): string | undefined {
  let cents = 0n;
  for (const { amount } of rows) {
    const money = positive(amount);
    if (money === undefined) return undefined;
    cents += BigInt(money.replace(".", "") || "0");
  }
  const digits = String(cents).padStart(3, "0");
  return `${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

/** The answer to send; null for one taken back; undefined while it is unfinished or cannot be read. */
export function toValue(question: ReturnQuestion, draft: unknown): unknown {
  switch (question.control) {
    case "yes_no":
      return draft;
    case "choice":
    case "country":
      return draft || null;
    case "date":
      return draft === "" ? null : isDay(draft as string) ? draft : undefined;
    case "money": {
      const amount = positive(draft as string);
      return amount === "" ? null : amount;
    }
    case "number": {
      const number = readNumber(draft as string);
      return number === "" ? null : number;
    }
    case "lots": {
      const { none, rows, done } = draft as LotsDraft;
      if (!done) return undefined;
      if (none !== false) return none ? [] : null;
      if (rows.length === 0 || rows.some((row, at) => lotProblem(question, row, rows.slice(0, at)))) return undefined;
      return rows.map(({ day, shares }) => ({ day, shares: readNumber(shares) }));
    }
    case "credits": {
      const { rows, done } = draft as CreditsDraft;
      if (!done || rows.some((row) => creditProblem(question, row))) return undefined;
      return rows.length === 0 ? null : rows.map(({ day, amount }) => ({ day, amount: positive(amount) }));
    }
    case "items": {
      const { picked, none, done } = draft as ItemsDraft;
      // Ticked and unticked again: there is no answer, and nothing wrong with that.
      return !done ? undefined : none || picked.length > 0 ? picked : null;
    }
    case "amounts": {
      const { typed, done } = draft as AmountsDraft;
      const amounts = Object.entries(typed).map(([option, text]) => [option, positive(text)] as const);
      if (!done || amounts.some(([, amount]) => amount === undefined)) return undefined;
      return Object.fromEntries(amounts.filter(([, amount]) => amount !== ""));
    }
  }
}

const whole = (draft: unknown): unknown => (typeof draft === "object" && draft !== null ? { ...draft, done: true } : draft);
/** Whether what is typed can be sent as it stands. A list can be complete and still wait for its button. */
export const isReadable = (question: ReturnQuestion, draft: unknown) => toValue(question, whole(draft)) !== undefined;

type Store = AnswerStore<ReturnQuestion, ReturnQuestions>;
const waits = (store: Store) => (question: ReturnQuestion) =>
  store.isUnfinished(question) && isReadable(question, store.draftOf(question)) && !store.get().entries[keyOf(question)]?.conflict;
/** Sends every list that is complete and only waits for its button: whoever goes on is done with it. */
export function saveLists(store: Store): void {
  for (const question of store.stuck().filter(waits(store))) store.edit(question, whole(store.draftOf(question)), true);
}
/** What going on would lose: not readable, refused, or changed elsewhere. */
export const heldBack = (store: Store) => store.stuck().filter((question) => !waits(store)(question));

const stores = new Map<string, Store>();
export function returnQuestionStore(id: string): Store {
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
/** The same for whatever is worked out from them, or shows what the paper was told. */
export function afterSaving<T>(load: (id: string) => Promise<T>) {
  return async (id: string): Promise<T> => {
    await Promise.all([interviewStore(id).settled(), returnQuestionStore(id).settled(), paperSettled(id)]);
    return load(id);
  };
}
export const forgetReturnQuestions = (id?: string) => (id === undefined ? stores.clear() : void stores.delete(id));

/** About how many there will be in all, for the page to say before the first one. Counted on invented people with a W-2:
 *  2 to 5 for somebody alone, 7 with a spouse, 9 with two children, 14 with both. */
export const aboutHowMany = (interview: Interview | undefined): number => {
  const dependents = interview?.questions.find((q) => q.id === "dependents")?.value;
  return 5 + (interview && isMarried(interview) ? 3 : 0) + (Array.isArray(dependents) ? 3 * dependents.length : 0);
};
/** What still waits for an answer: a choice the law only offers does not, unless the return that was sent made it. */
export const openQuestions = (sheet: ReturnQuestions) =>
  sheet.questions.filter((q) => ((q.needed || q.note === "used_on_return") && q.state === "open") || q.problem !== undefined);
/** The return does not wait for it: a choice the law offers, or something that only the comparison of two ways needs. */
export const canSkip = (q: ReturnQuestion) => q.optional || q.note === "for_the_comparison";
/** The couple's choice of a joint return is open, and nobody has turned it down or decided it with the other. */
export const isUndecided = (sheet: ReturnQuestions) => {
  const cards = sheet.questions.filter((q) => q.id === "joint_choice");
  return cards.some((q) => q.state !== "answered") && !cards.some((q) => q.value === "do_not_choose");
};
export const bothChoose = (sheet: ReturnQuestions) => {
  const cards = sheet.questions.filter((q) => q.id === "joint_choice");
  return cards.length > 0 && cards.every((q) => q.value === "choose");
};
/** The person said that no Form W-2 came, or that there was no job. */
export const saysNoPay = (sheet: ReturnQuestions | undefined): boolean => {
  const said = (id: string) => sheet?.questions.find((q) => q.id === id)?.value;
  return said("any_w2") === false || (said("any_job") === false && said("any_w2") !== true);
};
/** "I don't know" where the calculation cannot do without the answer. */
export const unknownAnswers = (sheet: ReturnQuestions) =>
  sheet.questions.filter((q) =>
    sheet.problems.some((p) => p.code === "question_unknown" && p.params.question === q.id && (p.params.person ?? "taxpayer") === q.person),
  );
/** An election or a claim: both sides are explained, and nothing is chosen for anyone. */
export const isElection = (q: Pick<ReturnQuestion, "options">) => q.options.some((option) => option.startsWith("do_not_"));

import { ApiError } from "@/lib/api";
import { isDay } from "@/lib/days";
import { formsApi, type Goal, type PaperQuestion, type PaperQuestions } from "@/lib/forms";
import { AnswerStore, interviewStore, type Asked } from "@/lib/interview-store";
import { returnQuestionStore } from "@/lib/return-questions";

/** A question of the paper as the store keeps it: "I will write it by hand" is its "unknown". */
export type PaperItem = Omit<PaperQuestion, "state"> & { state: Asked["state"] };
export type PaperSheet = Omit<PaperQuestions, "questions"> & { questions: PaperItem[] };
type Column = PaperQuestion["columns"][number];

const sheetOf = (view: PaperQuestions): PaperSheet => ({
  ...view,
  questions: view.questions.map((q) => ({ ...q, state: q.state === "by_hand" ? "unknown" : q.state })),
});

// ── what a control holds while someone is typing ─────────────────────────────
export type Row = Record<string, string>;
/** `none`: said that there is nothing to list. */
export type RowsDraft = { none: boolean; rows: Row[] };

/** Rows that the forms ask for one by one, so that none can be added or left out: the years, the articles of a treaty. */
export function fixedRows({ id, params }: Pick<PaperQuestion, "id" | "params">): { column: string; values: string[] } | undefined {
  const [column, values] = id === "days_present" ? ["year", params.years] : id === "treaty_months_claimed" ? ["article", params.articles] : [];
  return column && Array.isArray(values) ? { column, values: values.map(String) } : undefined;
}
export const emptyRow = ({ columns }: Pick<PaperQuestion, "columns">): Row => Object.fromEntries(columns.map(({ id }) => [id, ""]));
const say = (value: unknown) => (value === true ? "yes" : value === false ? "no" : value == null ? "" : String(value));

export function toDraft(question: PaperItem): unknown {
  const { control, value } = question;
  if (control === "yes_no") return typeof value === "boolean" ? value : null;
  if (control !== "rows") return say(value);
  const rows = (Array.isArray(value) ? (value as Record<string, unknown>[]) : []).map((row): Row => ({
    ...emptyRow(question),
    ...Object.fromEntries(Object.entries(row).map(([name, said]) => [name, say(said)])),
  }));
  const fixed = fixedRows(question);
  if (fixed)
    return {
      none: false,
      rows: fixed.values.map((name) => rows.find((row) => row[fixed.column] === name) ?? { ...emptyRow(question), [fixed.column]: name }),
    } satisfies RowsDraft;
  const none = Array.isArray(value) && value.length === 0;
  // One to fill in stands there from the start, unless "none" is an answer as well.
  return { none, rows: rows.length > 0 || none || question.options.includes("none") ? rows : [emptyRow(question)] } satisfies RowsDraft;
}

/** One value as it is sent; null for nothing there; undefined while it cannot be read. */
function read({ control, most }: Pick<Column, "control" | "most">, typed: string): unknown {
  const text = typed.trim();
  if (text === "") return null;
  if (control === "yes_no") return text === "yes";
  if (control === "date") return isDay(text) ? text : undefined;
  if (control === "number") {
    const plain = text.normalize("NFKC");
    return /^\d{1,4}$/.test(plain) && (most === null || Number(plain) <= most) ? Number(plain) : undefined;
  }
  return text;
}

export type RowProblem = "empty" | "unreadable" | "reversed" | "overlap";
/** What keeps a row from being an answer, and in which field. */
export function rowProblem(question: Pick<PaperQuestion, "id" | "columns">, rows: Row[], at: number): { column: string; what: RowProblem } | undefined {
  const row = rows[at]!;
  for (const column of question.columns) {
    const value = read(column, row[column.id] ?? "");
    if (value === undefined) return { column: column.id, what: "unreadable" };
    if (value === null && !column.optional) return { column: column.id, what: "empty" };
  }
  if (question.id !== "visits") return undefined;
  if (row.departed && row.departed < row.entered!) return { column: "departed", what: "reversed" };
  // One stay after the other: nobody comes back before they have left.
  const crossed = rows.some((other, i) => i !== at && other.entered! <= row.entered! && (other.entered! < row.entered! || i < at) && (other.departed || "9999") > row.entered!);
  return crossed ? { column: "entered", what: "overlap" } : undefined;
}

export function toValue(question: PaperItem, draft: unknown): unknown {
  if (question.control === "yes_no") return draft;
  if (question.control !== "rows") return read(question, draft as string);
  const { none, rows } = draft as RowsDraft;
  if (none) return [];
  const fixed = fixedRows(question);
  const blank = (row: Row) => question.columns.every(({ id }) => id === fixed?.column || !row[id]?.trim());
  if (rows.every(blank)) return null;
  if (rows.some((_, i) => rowProblem(question, rows, i))) return undefined;
  return rows.map((row) =>
    Object.fromEntries(question.columns.flatMap((column) => {
      const value = read(column, row[column.id] ?? "");
      return value === null ? [] : [[column.id, value]];
    })),
  );
}

// ── the stores ───────────────────────────────────────────────────────────────
export type PaperStore = AnswerStore<PaperItem, PaperSheet>;
/** The server keeps an answer that does not go with the other answers, and asks again. To the page that is a refusal: what
 *  was typed stays in its field, and the reason beside it. */
export const UNFIT = "answer_does_not_fit";

const stores = new Map<string, Map<Goal | undefined, PaperStore>>();
export function paperStore(id: string, goal?: Goal): PaperStore {
  const own = stores.get(id) ?? new Map<Goal | undefined, PaperStore>();
  stores.set(id, own);
  let store = own.get(goal);
  if (!store) {
    store = new AnswerStore<PaperItem, PaperSheet>(id, {
      load: async () => {
        // What the paper asks depends on the figures.
        await Promise.all([interviewStore(id).settled(), returnQuestionStore(id).settled()]);
        return sheetOf(await formsApi.paperQuestions(id, goal));
      },
      save: async (_, { state, ...change }) => {
        const view = await formsApi.savePaperAnswer(id, { ...change, goal, state: state === "unknown" ? "by_hand" : state === "answered" ? "answered" : "clear" });
        const now = view.questions.find((q) => q.id === change.question && q.person === change.person);
        if (state === "answered" && now?.state === "open") throw new ApiError(UNFIT, 422);
        return sheetOf(view);
      },
      toDraft,
      toValue,
    });
    own.set(goal, store);
  }
  return store;
}
/** Resolves when no answer of the paper is on its way any more. */
export const paperSettled = async (id: string): Promise<void> => {
  await Promise.all([...(stores.get(id)?.values() ?? [])].map((store) => store.settled()));
};
export const forgetPaper = (id?: string) => (id === undefined ? stores.clear() : void stores.delete(id));

/** What still waits: a question nobody has to answer does not. */
export const openPaper = (sheet: PaperSheet) => sheet.questions.filter((q) => q.state === "open" && !q.optional);

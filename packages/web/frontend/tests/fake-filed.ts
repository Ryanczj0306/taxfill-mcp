import type { CheckupView } from "../src/components/checkup/types";
import type { Filed, FiledInput, FiledRecord, FilingHistory, Preview, ReturnAnswerChange, ReturnQuestions } from "../src/lib/api";
import routes from "./checkup-routes.fixture.json" with { type: "json" };
import type { Reply } from "./fake-return";

export type Refusal = { error: { code: string; params: Record<string, unknown> } };
export const ROUTES = routes as unknown as {
  filed_empty: FiledRecord; filed: FiledRecord; import_preview: Preview; lines_refused: Refusal;
  questions_round: ReturnQuestions; questions_elsewhere: ReturnQuestions; questions_first_year_choice: ReturnQuestions;
  questions_answered: ReturnQuestions; questions_filing_status: ReturnQuestions; questions_without_w2: ReturnQuestions; questions_family: ReturnQuestions;
  checkup_differences: CheckupView;
};
export const refuse = (status: number, code: string, params: object = {}): Reply => ({ status, body: { error: { code, params } } });
const INPUT = ["form", "filing_status", "lines", "boxes", "copies", "confirmed", "revision"];

/**
 * The filed return, its history and the return questions of one checkup, in memory and in the contract's shapes. It
 * takes real answers of the routes as its data and holds no tax rule.
 */
export class FakeFiled {
  filed: Filed | null = null;
  history: FilingHistory = structuredClone(ROUTES.filed_empty.history);
  sheet: ReturnQuestions = structuredClone(ROUTES.questions_round);
  checkup: CheckupView = ROUTES.checkup_differences;
  /** What the next PDFs lead to, one after the other. */
  imports: Reply[] = [];
  /** The last days of this person's return. */
  days: Partial<Pick<FiledRecord, "due" | "due_abroad" | "due_abroad_sure" | "due_extended">> = {};
  /** Laid over the next answer to a save of the lines or the history. */
  next?: Reply;
  /** Called after a return answer is saved, to bring up the next round. */
  round?: (sheet: ReturnQuestions) => void;
  private turn = 1;
  private asked = 1;

  /** As another window would. */
  change(part: { filed?: Filed | null; history?: FilingHistory }) {
    Object.assign(this, part);
    this.turn += 1;
  }
  answerElsewhere(question: string, value: unknown) {
    Object.assign(this.sheet.questions.find((q) => q.id === question)!, { state: "answered", value });
    this.asked += 1;
  }
  record(): FiledRecord {
    return { ...ROUTES.filed_empty, ...this.days, revision: `f${this.turn}`, filed: this.filed, history: this.history };
  }
  questions(): ReturnQuestions {
    return structuredClone({ ...this.sheet, revision: `q${this.asked}` });
  }

  handle(method: string, rest: string, body: unknown): Reply | undefined {
    if (rest === "/filed/import") return this.imports.shift() ?? { status: 200, body: ROUTES.import_preview };
    if (rest === "/filed" && method === "GET") return { status: 200, body: this.record() };
    if (rest === "/filed" && method === "DELETE") {
      this.change({ filed: null, history: structuredClone(ROUTES.filed_empty.history) });
      return { status: 204 };
    }
    if (rest === "/filed" || rest === "/filed/history") {
      const { revision, ...sent } = body as { revision: string };
      if (revision !== `f${this.turn}`) return refuse(409, "changed_elsewhere");
      const laid = this.next;
      this.next = undefined;
      if (laid) return laid;
      if (rest === "/filed/history") this.change({ history: (sent as { history: FilingHistory }).history });
      else {
        if (Object.keys(sent).some((key) => !INPUT.includes(key))) return refuse(422, "invalid_request");
        const input = sent as FiledInput;
        if (!Object.keys(input.lines).some((form) => form.startsWith("f1040"))) return refuse(422, "nothing_entered", { problems: [{ code: "nothing_entered", params: {} }] });
        this.change({ filed: this.keep(input) });
      }
      return { status: 200, body: this.record() };
    }
    if (rest === "/return-questions") return { status: 200, body: this.questions() };
    if (rest === "/return-answers") return this.answer(body as ReturnAnswerChange);
    if (rest === "/checkup") return { status: 200, body: this.checkup };
    return undefined;
  }

  private keep(input: FiledInput): Filed {
    const waits = (form: string, line: string, confirm: boolean) => confirm && !input.confirmed[form]?.includes(line);
    const to_confirm = [
      ...Object.entries(input.lines).flatMap(([form, rows]) =>
        Object.entries(rows).flatMap(([line, { confirm }]) => (waits(form, line, confirm) ? [{ form, line }] : [])),
      ),
      ...Object.entries(input.boxes).flatMap(([form, boxes]) =>
        Object.entries(boxes).flatMap(([line, { checked, confirm }]) =>
          // Only the box the chosen status was read from; a corrected status has none.
          line === `filing_status.${input.filing_status}` && checked && waits(form, line, confirm) ? [{ form, line }] : [],
        ),
      ),
    ];
    return { ...input, to_confirm } as Filed;
  }

  private answer(change: ReturnAnswerChange): Reply {
    if (change.revision !== `q${this.asked}`) return refuse(409, "changed_elsewhere");
    const question = this.sheet.questions.find((q) => q.id === change.question && q.person === change.person);
    if (!question) return refuse(422, "question_not_available");
    const { problem: _, ...rest } = question;
    const state = change.state === "clear" ? ("open" as const) : change.state;
    const kept = { ...rest, state, value: change.value ?? null, needed: state === "open" && !question.optional };
    // Answered ones go last, as the server sends them.
    const others = this.sheet.questions.filter((q) => q !== question);
    this.sheet = { ...this.sheet, questions: kept.state === "answered" ? [...others, kept] : [kept, ...others] };
    this.asked += 1;
    this.round?.(this.sheet);
    return { status: 200, body: this.questions() };
  }
}

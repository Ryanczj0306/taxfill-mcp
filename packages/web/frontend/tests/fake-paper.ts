import type { CalculationView, FormsView, PaperAnswer, PaperQuestions } from "../src/lib/forms";
import type { Reply } from "./fake-return";
import routes from "./forms-routes.fixture.json" with { type: "json" };

const all = routes as unknown as {
  calculation: CalculationView; calculation_nonresident: CalculationView; calculation_without_figures: CalculationView;
  forms_new: FormsView; forms_new_checked: FormsView; forms_amend: FormsView; forms_without_figures: FormsView;
  paper_questions: PaperQuestions; paper_questions_answered: PaperQuestions; paper_questions_new: PaperQuestions; paper_questions_amend: PaperQuestions;
};
/** Real answers of the server, to change in a test. */
export const PAPER = all;

/** The figures, the forms and the paper's questions of one return, as the server's own fixtures. It works nothing out. */
export class FakePaper {
  figures = structuredClone(all.calculation);
  forms = structuredClone(all.forms_new);
  sheet = structuredClone(all.paper_questions_new);
  /** Answers that the server would keep without using them. */
  unfit: string[] = [];
  private turn = 1;

  handle(method: string, rest: string, body: unknown): Reply | undefined {
    const [path] = rest.split("?");
    if (method === "GET" && path === "/calculation") return { status: 200, body: this.figures };
    if (method === "GET" && path === "/forms") return { status: 200, body: this.forms };
    if (method === "GET" && path === "/paper-questions") return { status: 200, body: this.sheet };
    if (method !== "PUT" || path !== "/paper-answers") return undefined;
    const change = body as PaperAnswer;
    if (change.revision !== this.sheet.revision) return { status: 409, body: { error: { code: "changed_elsewhere", params: {} } } };
    const asked = this.sheet.questions.find((q) => q.id === change.question && q.person === change.person);
    if (!asked) return { status: 422, body: { error: { code: "question_not_available", params: {} } } };
    asked.state = change.state === "clear" || this.unfit.includes(asked.id) ? "open" : change.state;
    asked.value = change.state === "answered" ? (change.value as typeof asked.value) : null;
    this.turn += 1;
    this.sheet = { ...structuredClone(this.sheet), revision: `paper${this.turn}` };
    return { status: 200, body: this.sheet };
  }
}

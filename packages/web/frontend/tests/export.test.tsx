import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { AppProvider } from "../src/app-context";
import { forgetTold, tell } from "../src/components/export/told";
import { gaps, leftEmpty, splitName, toPersonal, whyWrong } from "../src/components/export/typed";
import { LanguageProvider, translate, type MessageKey, type Params } from "../src/i18n";
import type { Language } from "../src/lib/api";
import type { FilingSteps, FormsView, Goal } from "../src/lib/forms";
import { formatDate } from "../src/lib/format";
import { navigate } from "../src/lib/router";
import { ExportPage } from "../src/pages/export";
import { StepsPage } from "../src/pages/export-steps";
import { HistoryPage } from "../src/pages/history";
import { ReportPage } from "../src/pages/report";
import checkups from "./checkup-routes.fixture.json";
import routes from "./forms-routes.fixture.json";
import { studentReturn } from "./fake-return";

const fixture = routes as unknown as Record<string, FormsView & FilingSteps>;
const LANGUAGES: Language[] = ["en", "zh"];
const say = (language: Language) => (key: MessageKey, params?: Params) => translate(language, key, params);
const en = say("en");
const ROW = { id: "r_1", year: 2025, return_id: "default", kind: "new", stage: "documents", exported: null, outdated: false, documents: 1, updated: null };

type Answer = { status: number; body?: unknown; headers?: Record<string, string> };
let forms: Answer;
let steps: (asked: Record<string, unknown>) => Answer;
let exported: Answer;
let history: unknown[];
let checkup: unknown;
let sent: { path: string; body: Record<string, unknown> }[];
const PDF: Answer = {
  status: 200,
  body: "%PDF",
  headers: { "Content-Disposition": 'attachment; filename="TaxFill-2025-Form-1040.pdf"', "X-TaxFill-Stamp": "none", "X-TaxFill-Revision": "after" },
};
beforeEach(() => {
  sent = [];
  forms = { status: 200, body: fixture.forms_new_checked };
  steps = () => ({ status: 200, body: fixture.steps_refund });
  exported = PDF;
  history = routes.history;
  forgetTold();
  checkup = checkups.checkup_differences;
  const student = studentReturn();
  URL.createObjectURL = () => "blob:made";
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const asked = init.body ? JSON.parse(String(init.body)) : undefined;
    if (asked) sent.push({ path, body: asked });
    const replies: Record<string, () => Answer> = {
      "/api/app": () => ({ status: 200, body: { version: "0.1.0", workspace: "~", years: [{ year: 2025, status: "filing", checkup: true, goal: "file" }] } }),
      "/api/returns": () => ({ status: 200, body: [ROW] }),
      "/api/returns/r_1/interview": () => ({ status: 200, body: student.interview() }),
      "/api/returns/r_1/forms": () => forms,
      "/api/returns/r_1/export": () => exported,
      "/api/returns/r_1/filing-steps": () => steps(asked),
      "/api/returns/r_1/checkup": () => ({ status: 200, body: checkup }),
      "/api/history": () => ({ status: 200, body: history }),
    };
    const { status, body, headers } = replies[path.split("?")[0]!]?.() ?? { status: 404, body: { error: { code: "not_found", params: {} } } };
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers });
  });
  window.history.replaceState(null, "", "#/returns/r_1/export");
});

const APP = { version: "0.1.0", workspace: "~", years: [{ year: 2025, status: "filing" as const, checkup: true, goal: "file" as const }] };
const show = (page: React.ReactNode, language: Language = "en") =>
  render(
    <LanguageProvider language={language}>
      <AppProvider app={APP} choice={language} setChoice={async () => {}}>
        <main>{page}</main>
      </AppProvider>
    </LanguageProvider>,
  );
const showExport = async (name: string, language: Language = "en", goal?: Goal) => {
  forms = { status: 200, body: fixture[name] };
  const shown = show(<ExportPage id="r_1" goal={goal} />, language);
  await screen.findByRole("heading", { level: 2, name: say(language)(name.includes("without") || name.includes("missing") ? "results.open.title" : "export.make.title") });
  return shown;
};
const clean = async (container: HTMLElement) => {
  const { violations } = await axe.run(container, { rules: { region: { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};
/** No code of the server and no hole in a sentence. */
const readable = (container: HTMLElement, name: string) => {
  expect(container.textContent, name).not.toMatch(/\{\w+\}|undefined|\[object|NaN|Code: |代码：/);
  expect(container.textContent, name).not.toMatch(/\b[a-z]+_[a-z_]+\b/);
  expect(container.textContent, name).not.toMatch(/(?<!read |updated |[\d-])\d{4}-\d{2}-\d{2}(?![\d-])/); // a day as the server writes it, but for those of a source
};

// ── what is typed ────────────────────────────────────────────────────────────
test("the body has what was typed, by its place, without the other kind of address", () => {
  const typed = { "taxpayer.first": "Quillon", "dependent_1.tax_id": "999-88-4588", "address.city": "Recife", "address.zip": "62704",
    "address.foreign_country": "BR", "bank.kind": "", phone: " ", home_address: "12 Example Road", spouse_address: "7 Example Lane" };
  expect(toPersonal(typed, "abroad")).toEqual({
    people: { taxpayer: { first: "Quillon" }, dependent_1: { tax_id: "999-88-4588" } }, address: { city: "Recife", foreign_country: "BR" }, home_address: "12 Example Road", spouse_address: "7 Example Lane",
  });
  expect(toPersonal(typed, "us").address).toEqual({ city: "Recife", zip: "62704" });
});
test("an account is all three or nothing, and an address abroad has a country", () => {
  expect(Object.keys(gaps({ "bank.routing": "123456780" }, "us"))).toEqual(["bank.account", "bank.kind"]);
  expect(gaps({ "bank.routing": " " }, "us")).toEqual({});
  expect(Object.keys(gaps({ "address.city": "Recife" }, "abroad"))).toEqual(["address.foreign_country"]);
  expect(gaps({ "address.zip": "62704" }, "abroad")).toEqual({});
});
test("a name is offered in its two parts only when the form can print it", () => {
  expect(splitName("Quillon A. Zyzzyva")).toEqual({ first: "Quillon A.", last: "Zyzzyva" });
  expect(splitName("测试 样本")).toBeUndefined();
  expect(splitName("Quillon")).toBeUndefined();
});
test("what is left empty is named by page, without what most people do not have", () => {
  const [first] = leftEmpty(fixture.forms_new_checked!.blanks, { "taxpayer.first": "Quillon", "taxpayer.last": "Zyzzyva" }, "us");
  expect(first).toMatchObject({ sheet: "f1040", page: 1 });
  expect(first!.names).toContain("taxpayer.tax_id");
  expect(first!.names).not.toContain("taxpayer.first");
  const all = leftEmpty(fixture.forms_new_checked!.blanks, {}, "us").flatMap(({ names }) => names);
  for (const name of ["phone", "email", "taxpayer.ip_pin", "address.apt", "address.foreign_country"]) expect(all).not.toContain(name);
});
test("a refusal says what is wrong with that detail", () => {
  expect(whyWrong("invalid_request", "spouse.tax_id")).toBe("export.wrong.tax_id");
  expect(whyWrong("does_not_fit", "taxpayer.last")).toBe("export.wrong.fit");
  expect(whyWrong("not_printable", "address.city")).toBe("export.wrong.latin");
});

// ── the export ───────────────────────────────────────────────────────────────
for (const language of LANGUAGES)
  test(`every packet can be exported from a page without holes and codes, ${language}`, async () => {
    for (const name of Object.keys(fixture).filter((one) => one.startsWith("forms_"))) {
      const { container, unmount } = await showExport(name, language);
      readable(container, name);
      await clean(container);
      unmount();
    }
  }, 60_000);

test("the button says what comes out", async () => {
  const { unmount } = await showExport("forms_new_checked");
  expect(screen.getByRole("button", { name: en("export.make.draft") })).toBeVisible();
  await userEvent.click(screen.getByRole("checkbox", { name: en("export.hand.will") }));
  expect(screen.getByRole("button", { name: en("export.make.final") })).toBeVisible();
  unmount();
  // Ticks cannot make up for what nobody has checked.
  await showExport("forms_new");
  await userEvent.click(screen.getByRole("checkbox", { name: en("export.hand.will") }));
  expect(screen.getByRole("button", { name: en("export.make.draft") })).toBeVisible();
});

test("a draft is to look at: nobody is told to complete or sign it", async () => {
  await showExport("forms_new");
  exported = { ...PDF, headers: { ...PDF.headers, "X-TaxFill-Stamp": "not_checked,question_open,by_hand_open" } };
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  await screen.findByRole("heading", { name: en("export.done.title_draft") });
  expect(screen.getByText(en("export.done.look_draft"))).toBeVisible();
  expect(screen.queryByText(en("export.done.look"))).toBeNull();
  expect(screen.queryByRole("heading", { name: en("export.done.hand") })).toBeNull();
});

test("a comparison asks for no personal details and sends none", async () => {
  await showExport("forms_compare", "en", "compare");
  expect(screen.queryByRole("textbox")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: en("export.make.compare") }));
  await screen.findByRole("heading", { name: en("export.done.title") });
  expect(sent.at(-1)!.body).toMatchObject({ goal: "compare", personal: {} });
});

test("the details go into one request, and nothing of them anywhere else", async () => {
  const { container } = await showExport("forms_new_changed");
  await userEvent.click(screen.getByRole("button", { name: en("export.names.use", { name: "Quillon Zyzzyva" }) }));
  const taxId = screen.getByLabelText(en("detail.tax_id"));
  fireEvent.change(taxId, { target: { value: "999-88-4586" } });
  expect(taxId).toHaveAttribute("autocomplete", "off");
  expect(taxId).not.toHaveAttribute("name");
  expect(taxId).toHaveAttribute("type", "text");
  expect(taxId.className).toContain("disc");
  expect(container.querySelector("form")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: en("export.tax_id.show_label", { name: en("export.group.taxpayer") }) }));
  expect(taxId.className).not.toContain("disc");
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  const heading = await screen.findByRole("heading", { name: en("export.done.title") });
  await waitFor(() => expect(heading).toHaveFocus());
  expect(sent).toHaveLength(1);
  expect(sent[0]!.body).toMatchObject({ personal: { people: { taxpayer: { first: "Quillon", last: "Zyzzyva", tax_id: "999-88-4586" } } }, acknowledged: [] });
  for (const place of [location.href, document.title, JSON.stringify({ ...localStorage }), JSON.stringify({ ...sessionStorage }), JSON.stringify(window.history.state)])
    expect(place).not.toMatch(/4586|Zyzzyva/);
  expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledTimes(1);
  // The address was left out: the pen is told where.
  expect(screen.getByText(new RegExp(`${en("detail.street")}.*${en("detail.zip")}`))).toBeVisible();
});

test("a refusal marks the detail, and the way there puts the cursor in it", async () => {
  await showExport("forms_new_checked");
  exported = { status: 422, body: { error: { code: "invalid_request", params: { fields: ["body.personal.taxpayer.tax_id"] } } } };
  fireEvent.change(screen.getByLabelText(en("detail.tax_id")), { target: { value: "123" } });
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  expect(await screen.findByText(en("export.wrong.title_one"))).toBeVisible();
  expect(screen.getByText(en("export.wrong.tax_id"))).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: en("export.wrong.go") }));
  await waitFor(() => expect(screen.getByLabelText(en("detail.tax_id"))).toHaveFocus());
  await userEvent.type(screen.getByLabelText(en("detail.tax_id")), "4");
  expect(screen.queryByText(en("export.wrong.tax_id"))).toBeNull();
});

test("after the file the page has the next revision, and says when the file is out of date", async () => {
  const { unmount } = await showExport("forms_new_checked");
  let files = 0;
  URL.createObjectURL = () => `blob:${++files}`;
  const revoked = vi.spyOn(URL, "revokeObjectURL");
  const city = screen.getByLabelText(en("detail.city"));
  fireEvent.change(city, { target: { value: "Springfield" } });
  const make = () => userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  await make();
  await screen.findByRole("heading", { name: en("export.done.title") });
  expect(screen.queryByText(en("export.done.stale"))).toBeNull();
  fireEvent.change(city, { target: { value: "Riverton" } });
  expect(screen.getByText(en("export.done.stale"))).toBeVisible();
  await make();
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]!.body.revision).toBe(PDF.headers!["X-TaxFill-Revision"]);
  await waitFor(() => expect(revoked.mock.calls).toEqual([["blob:1"]]));
  unmount();
  expect(revoked.mock.calls).toEqual([["blob:1"], ["blob:2"]]); // no file stays in the memory of the browser
});

test("nothing is made for a page that was left", async () => {
  const { unmount } = await showExport("forms_new_checked");
  let signal: AbortSignal | undefined;
  vi.stubGlobal("fetch", (_: string, init: RequestInit) => {
    signal = init.signal!;
    return new Promise(() => {});
  });
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  expect(signal!.aborted).toBe(false);
  unmount();
  expect(signal!.aborted).toBe(true);
});

test("half an account is not sent", async () => {
  await showExport("forms_new_changed");
  fireEvent.change(screen.getByLabelText(en("detail.routing")), { target: { value: "123456780" } });
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  expect(await screen.findByText(en("export.wrong.title", { count: 2 }))).toBeVisible();
  expect(sent).toEqual([]);
});

test("after a change elsewhere the page has the new forms and what was typed", async () => {
  await showExport("forms_new_checked");
  fireEvent.change(screen.getByLabelText(en("detail.city")), { target: { value: "Springfield" } });
  exported = { status: 409, body: { error: { code: "changed_elsewhere", params: {} } } };
  forms = { status: 200, body: { ...fixture.forms_new_checked, revision: "newer" } };
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  expect(await screen.findByText(en("export.make.changed"))).toBeVisible();
  expect(screen.getByLabelText(en("detail.city"))).toHaveValue("Springfield");
  exported = PDF;
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  await screen.findByRole("heading", { name: en("export.done.title") });
  expect(sent.at(-1)!.body.revision).toBe("newer");
});

test("the person is asked before the page is left, once something was typed", async () => {
  await showExport("forms_new_checked");
  const heard: string[] = [];
  const hear = () => void heard.push(location.hash);
  window.addEventListener("hashchange", hear);
  const go = async () => navigate("/settings");
  const closing = () => window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
  expect(closing()).toBe(true);
  fireEvent.change(screen.getByLabelText(en("detail.city")), { target: { value: "Springfield" } });
  expect(closing()).toBe(false);
  heard.length = 0;
  await go();
  const dialog = await screen.findByRole("dialog", { name: en("export.leave.title") });
  expect(location.hash).toBe("#/returns/r_1/export");
  expect(heard.filter((hash) => hash !== "#/returns/r_1/export")).toEqual([]);
  await userEvent.click(within(dialog).getByRole("button", { name: en("export.leave.stay") }));
  expect(screen.getByLabelText(en("detail.city"))).toHaveValue("Springfield");
  await go();
  await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: en("export.leave.go") }));
  await waitFor(() => expect(location.hash).toBe("#/settings"));
  window.removeEventListener("hashchange", hear);
});

// ── the steps ────────────────────────────────────────────────────────────────
for (const language of LANGUAGES)
  test(`every list of steps can be read, ${language}`, async () => {
    for (const name of Object.keys(fixture).filter((one) => one.startsWith("steps_"))) {
      steps = () => ({ status: 200, body: fixture[name] });
      const { container, unmount } = show(<StepsPage id="r_1" goal={fixture[name]!.goal} />, language);
      await waitFor(() => expect(container.querySelector("h2, [class*=font-semibold] + p")).not.toBeNull());
      readable(container, name);
      await clean(container);
      unmount();
    }
  }, 60_000);

test("a First-Year Choice that comes late is said with its last day", async () => {
  const owed = fixture.steps_owed!;
  const late = { ...owed.dates[0]!, code: "first_year_choice_late", params: { due: "2026-04-15", sure: true } };
  steps = () => ({ status: 200, body: { ...owed, dates: [late, ...owed.dates] } });
  const { container } = show(<StepsPage id="r_1" goal="file" />);
  await screen.findByText(/the last day was Apr 15, 2026/);
  readable(container, "a late choice");
  cleanup();
  // Nobody has said whether Form 4868 was sent.
  const maybe = { ...late, params: { due: "2026-04-15", sure: false, extended: "2026-10-15" } };
  steps = () => ({ status: 200, body: { ...owed, dates: [maybe, ...owed.dates] } });
  const again = show(<StepsPage id="r_1" goal="file" />);
  await screen.findByText(/If you did not send Form 4868, the last day was Apr 15, 2026.*the last day is Oct 15, 2026/);
  readable(again.container, "a choice that may be late");
});

test("no address and no way to pay before the person has said where they live and how they pay", async () => {
  steps = () => ({ status: 200, body: fixture.steps_owed });
  show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("steps.address_waits_pay"))).toBeVisible();
  expect(screen.queryByText("Louisville, KY 40293-1000")).toBeNull();
  expect(screen.queryByText(/United States Treasury/)).toBeNull();
  expect(screen.queryByRole("button", { name: en("steps.print") })).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText(en("steps.ask.where")), "TX");
  expect(screen.queryByText("Louisville, KY 40293-1000")).toBeNull();
  await userEvent.click(screen.getByRole("radio", { name: en("steps.ask.pay_check") }));
  expect(await screen.findByText("Louisville, KY 40293-1000")).toBeVisible();
  expect(screen.getByText(/United States Treasury/)).toBeVisible();
  expect(screen.getByRole("button", { name: en("steps.print") })).toBeVisible();
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ goal: "file", state: "TX", foreign: false, paid_online: false, deposit: false }));
  await userEvent.selectOptions(screen.getByLabelText(en("steps.ask.where")), en("steps.ask.abroad"));
  await waitFor(() => expect(sent.at(-1)!.body).toMatchObject({ state: null, foreign: true }));
});

test("a day that is over in the usual case says at once who has longer, and one that is ahead folds that away", async () => {
  steps = () => ({ status: 200, body: fixture.steps_refund });
  show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("results.dates.unsure"))).toBeVisible();
  expect(screen.queryByText(en("steps.passed"))).toBeNull();
  expect(screen.getAllByText(en("steps.later")).length).toBeGreaterThan(0);
  expect(screen.getByText(en("steps.weekend"))).toBeVisible();
});

test("what the export was told is not asked again on the steps", async () => {
  tell("r_1", { "address.state": "TX" }, "us", true);
  steps = () => ({ status: 200, body: fixture.steps_owed });
  show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("steps.ask.told"))).toBeVisible();
  expect(screen.getByLabelText(en("steps.ask.where"))).toHaveValue("TX");
});

test("a packet that is stamped has no steps for signing or mailing", async () => {
  steps = () => ({ status: 200, body: fixture.steps_stamped });
  show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("steps.draft.title"))).toBeVisible();
  for (const part of ["sign", "assemble", "mail", "keep"] as const) expect(screen.queryByRole("heading", { name: new RegExp(en(`steps.${part}`)) })).toBeNull();
  expect(screen.getByRole("link", { name: en("nav.export") })).toHaveAttribute("href", "#/returns/r_1/export?goal=file");
});

// ── accounts abroad ──
test.each(LANGUAGES)("in %s, a return that Form 8938 goes with is not called ready", async (language) => {
  const t = say(language);
  const { by_hand, notes } = fixture.forms_savings!;
  forms = { status: 200, body: { ...fixture.forms_new_checked!, by_hand, notes } };
  const { container } = show(<ExportPage id="r_1" />, language);
  for (const box of await screen.findAllByRole("checkbox")) if (!(box as HTMLInputElement).checked) await userEvent.click(box);
  await userEvent.click(screen.getByRole("button", { name: t("export.make.final") }));
  expect(await screen.findByRole("heading", { name: t("export.done.title_8938") })).toBeVisible();
  expect(screen.getByText(t("export.done.missing_8938"))).toBeVisible();
  expect(screen.queryByRole("heading", { name: t("export.done.title") })).toBeNull();
  readable(container, language);
});

test.each(LANGUAGES)("in %s, the steps say where Form 8938 is and give the FBAR a place of its own", async (language) => {
  const t = say(language);
  steps = () => ({ status: 200, body: fixture.steps_savings });
  show(<StepsPage id="r_1" goal="file" />, language);
  const whole = (await screen.findByRole("heading", { name: new RegExp(t("steps.assemble")) })).closest("section")!;
  expect(within(whole).getByRole("link", { name: new RegExp(`^${t("steps.8938.form").replace(/[().]/g, "\\$&")}`) })).toHaveAttribute("href", "https://www.irs.gov/pub/irs-prior/f8938--2021.pdf");
  expect(whole).toHaveTextContent("$80,051");
  expect(whole).toHaveTextContent("$78,938");
  const beside = screen.getByRole("heading", { name: new RegExp(t("steps.beside")) }).closest("section")!;
  for (const text of [formatDate("2026-04-15", language), formatDate("2026-10-15", language), t("step_value.time.late"), "Example Bank of Pune", "$60,018", "$20,033"])
    expect(beside).toHaveTextContent(text);
  expect(beside).not.toHaveTextContent(t("steps.fbar.each"));
});

test("the FBAR waits for no page: it stands on the steps of a draft too, and each of two people has a list", async () => {
  const savings = fixture.steps_savings_stamped!;
  const [fbar] = savings.beside;
  const [own] = fbar!.params.accounts as { person: string }[];
  const both = { ...fbar!, params: { ...fbar!.params, each: true, amended: true, accounts: [own, { ...own, person: "spouse" }] } };
  steps = () => ({ status: 200, body: { ...savings, beside: [both] } });
  const { container } = show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("steps.draft.title"))).toBeVisible();
  const beside = screen.getByRole("heading", { name: new RegExp(en("steps.beside")) }).closest("section")!;
  expect(beside).toHaveTextContent(en("steps.fbar.each"));
  expect(beside).toHaveTextContent(en("steps.fbar.amended", { year: 2025 }));
  expect(within(beside).getAllByText(/\$80,051/)).toHaveLength(2);
  readable(container, "two lists");
});

// ── the joint return by choice ──
test.each(LANGUAGES)("in %s, a return that has to wait for the First-Year Choice says until when, and how to keep the time", async (language) => {
  const t = say(language);
  steps = () => ({ status: 200, body: fixture.steps_too_early });
  const { container } = show(<StepsPage id="r_1" goal="file" />, language);
  const early = (await screen.findByRole("heading", { name: `1. ${t("steps.early")}` })).closest("section")!;
  const day = (iso: string) => formatDate(iso, language);
  expect(early).toHaveTextContent(day("2026-06-02"));
  expect(early).toHaveTextContent(t("paper_step.ask_for_more_time", { by: day("2026-04-15"), until: day("2026-10-15") }));
  expect(early).toHaveTextContent(t("steps.extension_tax", { tax: "$9,880", paid: "$6,800", to_pay: "$3,080" }));
  for (const part of ["sign", "assemble", "mail", "keep"] as const) expect(screen.queryByRole("heading", { name: new RegExp(t(`steps.${part}`)) })).toBeNull();
  await clean(container);
  readable(container, language);
});

test("with an application for a number all of it goes to one address, wherever the couple lives", async () => {
  steps = () => ({ status: 200, body: fixture.steps_with_form_w7 });
  const { container } = show(<StepsPage id="r_1" goal="file" />);
  expect(await screen.findByText(en("steps.with_form_w7"))).toBeVisible();
  expect(container).toHaveTextContent("ITIN Operation");
  expect(container).not.toHaveTextContent(en("steps.address_waits"));
  const stack = [...container.querySelectorAll("ol.list-decimal")][0]!;
  expect(stack.firstElementChild).toHaveTextContent("Form W-7");
  expect(container).toHaveTextContent(en("step_value.section.g"));
});

test.each(LANGUAGES)("in %s, a couple reads what each does by hand, and may give the address of the other", async (language) => {
  const t = say(language);
  const { container } = await showExport("forms_both_from_october", language);
  expect(screen.getByText(t("stamp.too_early"))).toBeVisible();
  expect(screen.queryByText(t("export.open.none"))).toBeNull();
  expect(screen.getByText(t("export.hand.passport"))).toBeVisible();
  expect(screen.getByLabelText(t("detail.spouse_address"))).toHaveAccessibleDescription(t("export.spouse_address.hint"));
  await clean(container);
  readable(container, language);
});

// ── after a change ───────────────────────────────────────────────────────────
const OLD = { at: "2026-03-02T10:00:00+00:00", outdated: true };
for (const language of LANGUAGES)
  test(`a file that something changed after is not to be mailed, on both pages, ${language}`, async () => {
    const t = say(language);
    const title = t("export.old.title", { date: new Intl.DateTimeFormat(language === "zh" ? "zh-CN" : "en", { dateStyle: "medium" }).format(new Date(OLD.at)) });
    steps = () => ({ status: 200, body: { ...fixture.steps_refund, exported: OLD } });
    const first = show(<StepsPage id="r_1" goal="file" />, language);
    expect(await screen.findByText(title)).toBeVisible();
    expect(screen.getByText(t("export.old.sent"))).toBeVisible();
    expect(screen.getByRole("link", { name: new RegExp(t("return.next.again.title")) })).toHaveAttribute("href", expect.stringContaining("/export"));
    await clean(first.container);
    first.unmount();
    steps = () => ({ status: 200, body: { ...fixture.steps_refund, exported: { ...OLD, outdated: false } } });
    const same = show(<StepsPage id="r_1" goal="file" />, language);
    await waitFor(() => expect(same.container.querySelector("h2")).not.toBeNull());
    expect(screen.queryByText(title)).toBeNull();
    same.unmount();
    forms = { status: 200, body: { ...fixture.forms_new_checked, exported: OLD } };
    show(<ExportPage id="r_1" />, language);
    expect(await screen.findByText(title)).toBeVisible();
  });

for (const language of LANGUAGES)
  test(`a file that a change left without figures is not to be mailed either, ${language}`, async () => {
    const t = say(language);
    const title = t("export.old.title", { date: new Intl.DateTimeFormat(language === "zh" ? "zh-CN" : "en", { dateStyle: "medium" }).format(new Date(OLD.at)) });
    for (const [goal, body, sent] of [["file", fixture.forms_without_figures, "export.old.sent"], ["amend", fixture.forms_amend_missing, "export.old.sent.amend"]] as const)
      for (const page of [<ExportPage id="r_1" goal={goal} />, <StepsPage id="r_1" goal={goal} />]) {
        forms = { status: 200, body: { ...body, exported: OLD } };
        steps = () => ({ status: 422, body: { error: { code: "nothing_to_export", params: {} } } });
        const shown = show(page, language);
        expect(await screen.findByText(title)).toBeVisible();
        expect(screen.getByText(t("export.old.body"))).toBeVisible(); // and no word of a new export, which cannot be made yet
        expect(screen.getByText(t(sent))).toBeVisible();
        await clean(shown.container);
        shown.unmount();
      }
  });

test("the history says of a file that it is out of date", async () => {
  const one = structuredClone(routes.history[0]!) as { events: unknown[] };
  const made = { code: "exported", at: OLD.at, params: { goal: "file", stamp: [], sheets: ["f1040"], outdated: true } };
  one.events = [made, { ...made, at: "2026-03-01T10:00:00+00:00", params: { ...made.params, outdated: false } }];
  history = [one];
  const { container } = show(<HistoryPage />);
  await screen.findByRole("group");
  expect(container.textContent!.split(en("past.outdated"))).toHaveLength(2);
  expect(container.textContent).toContain(`. ${en("past.outdated")}`); // two sentences
  // The name of the link reads as one phrase, not "Open this return: : ...".
  expect(screen.getByRole("link").getAttribute("aria-label")).toMatch(new RegExp(`^${en("past.page.open")}: \\S`));
});

// ── the report and the history ───────────────────────────────────────────────
for (const language of LANGUAGES)
  test(`every checkup makes a report, ${language}`, async () => {
    for (const [name, view] of Object.entries(checkups).filter(([one]) => one.startsWith("checkup_"))) {
      checkup = view;
      const { container, unmount } = show(<ReportPage id="r_1" />, language);
      await screen.findByRole("heading", { level: 1, name: say(language)("report.title", { year: 2025 }) });
      readable(container, name);
      await clean(container);
      unmount();
    }
  }, 120_000);

test("the report has every difference open, with its reason and its source", async () => {
  const { container } = show(<ReportPage id="r_1" />);
  const card = await screen.findByRole("article", { name: /Form 1040, line 25a/ });
  for (const text of ["$6,200", "$6,800", "+$600"]) expect(within(card).getByText(text)).toBeVisible();
  for (const key of ["report.why", "report.how", "report.from"] as const) expect(within(card).getByText(en(key))).toBeVisible();
  expect(within(card).getByRole("link")).toHaveAttribute("href", expect.stringMatching(/^https:\/\/www\.irs\.gov\//));
  expect(container.textContent).toContain(en("report.made", { date: new Intl.DateTimeFormat("en", { dateStyle: "medium" }).format(new Date()), version: "0.1.0" }));
});

for (const language of LANGUAGES)
  test(`the history has a card for each return, its events and its amounts, ${language}`, async () => {
    const t = say(language);
    const { container } = show(<HistoryPage />, language);
    expect(await screen.findAllByRole("group")).toHaveLength(routes.history.length);
    readable(container, "history");
    await clean(container);
    const [first, second, third] = screen.getAllByRole("group") as HTMLElement[];
    expect(within(first!).getByText(t("past.page.outcome.refund", { amount: "$385" }))).toBeVisible();
    expect(within(second!).getByText(t("past.page.irs_adjusted")).nextElementSibling).toHaveTextContent("$1,945");
    expect(within(third!).getByText(t("past.page.problem"))).toBeVisible();
    expect(within(first!).getByRole("link")).toHaveAttribute("href", "#/returns/r_000000000000000000000001");
  });

test("an empty history says how it begins", async () => {
  history = [];
  show(<HistoryPage />);
  expect(await screen.findByRole("heading", { name: en("past.page.none.title") })).toBeVisible();
  expect(screen.getByRole("link", { name: en("past.page.none.action") })).toHaveAttribute("href", "#/");
});

// ── in the window of the desktop app ─────────────────────────────────────────
test.each(LANGUAGES)("in the app the page says where the file is once it is there, in %s", async (language) => {
  const { inShell, forgetSaved, listenToShell } = await import("../src/shell");
  const t = say(language);
  vi.stubGlobal("__TAXFILL_SHELL__", true);
  forgetSaved();
  listenToShell();
  expect(inShell()).toBe(true);
  const gone: string[] = [];
  vi.mocked(HTMLAnchorElement.prototype.click).mockImplementation(function (this: HTMLAnchorElement) {
    gone.push(this.getAttribute("href")!);
  });
  const arrived = (detail: unknown) => act(() => void window.dispatchEvent(new CustomEvent("taxfill:saved", { detail })));
  const { container } = await showExport("forms_new_checked", language);
  await userEvent.click(screen.getByRole("button", { name: t("export.make.draft") }));
  await screen.findByText(t("export.done.saving"));
  expect(container.textContent).not.toMatch(/browser|浏览器/);
  arrived(null);
  arrived({ name: 3 });
  expect(screen.queryByRole("button", { name: t("export.done.show") })).toBeNull();
  arrived({ name: "" }); // the disk was full, or the folder may not be used
  expect(screen.getByText(t("export.done.not_saved"))).toHaveAttribute("role", "status");
  expect(screen.queryByText(t("export.done.saving"))).toBeNull();
  expect(screen.queryByRole("button", { name: t("export.done.show") })).toBeNull();
  expect(screen.getByRole("button", { name: t("export.done.again") })).toBeVisible();
  arrived({ name: "TaxFill-2025-Form-1040 2.pdf" });
  expect(screen.getByText(t("export.done.saved", { name: "TaxFill-2025-Form-1040 2.pdf" }))).toHaveAttribute("role", "status");
  await userEvent.click(screen.getByRole("button", { name: t("export.done.show") }));
  expect(gone).toEqual(["blob:made", "taxfill-shell:show-file"]);
  await clean(container);
  // Another download: what was said is about the one before.
  await userEvent.click(screen.getByRole("button", { name: t("export.done.again") }));
  await screen.findByText(t("export.done.saving"));
});

test("in a browser the file is the browser's; printing is the window's own", async () => {
  const print = vi.fn();
  vi.stubGlobal("print", print);
  await showExport("forms_new_checked");
  await userEvent.click(screen.getByRole("button", { name: en("export.make.draft") }));
  await screen.findByText(en("export.done.where", { name: "TaxFill-2025-Form-1040.pdf" }));
  act(() => void window.dispatchEvent(new CustomEvent("taxfill:saved", { detail: { name: "x.pdf" } })));
  expect(screen.queryByRole("button", { name: en("export.done.show") })).toBeNull();
  cleanup();
  show(<ReportPage id="r_1" />);
  await userEvent.click(await screen.findByRole("button", { name: en("report.print") }));
  expect(print).toHaveBeenCalledOnce();
});

import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { AppProvider } from "../src/app-context";
import { makeWords } from "../src/components/checkup/words";
import { makeFacts } from "../src/components/forms/facts";
import { addressOf, find, leftAt, nextLeft, onPaper, stopsOf, waitsFor, WORDS } from "../src/components/forms/order";
import { forgetPictures } from "../src/components/forms/picture";
import { LanguageProvider, translate, type MessageKey, type Params } from "../src/i18n";
import { en as catalog } from "../src/i18n/en";
import type { Language, ReturnQuestion, TaxDocument } from "../src/lib/api";
import type { CheckState, FormsView, Item } from "../src/lib/forms";
import { parseRoute, useHash } from "../src/lib/router";
import { FormsPage } from "../src/pages/forms";
import { studentReturn } from "./fake-return";
import codes from "./forms.fixture.json";
import routes from "./forms-routes.fixture.json";

const fixture = routes as unknown as Record<string, FormsView>;
const view = (name: string) => structuredClone(fixture[name]!);
const VIEWS = Object.keys(fixture).filter((name) => name.startsWith("forms_"));
const LANGUAGES: Language[] = ["en", "zh"];
const say = (language: Language) => (key: MessageKey, params?: Params) => translate(language, key, params);
const en = say("en");
const W2 = "d_0000000000000003";

type Answer = { status: number; body: unknown };
let forms: FormsView;
/** What the server says to a confirmation. */
let confirm: (items: Item[], checked: boolean) => Answer;
let boxes: Record<string, string>;
let sent: { method: string; path: string; body: Record<string, unknown> }[];
let pictures: string[];
const refused = (code: string, status = 409): Answer => ({ status, body: { error: { code, params: {} } } });
/** The same packet with these items in another state. */
const marked = (now: FormsView, items: Item[], state: CheckState): FormsView => {
  const next = structuredClone(now);
  for (const { sheet, line } of items) {
    for (const cell of next.cells[sheet] ?? []) if (cell.line === line) cell.state = state;
    for (const page of next.statements) if (page.code === sheet) page.state = state;
  }
  const all = [...Object.values(next.cells).flat(), ...next.statements];
  next.progress.checked = all.filter((one) => one.state === "checked").length;
  next.revision = `${now.revision.slice(0, -1)}${next.progress.checked % 10}`;
  return next;
};

beforeEach(() => {
  sent = [];
  pictures = [];
  boxes = { "1": "68000.00", "2": "6900.00" };
  confirm = (items, checked) => ({ status: 200, body: (forms = marked(forms, items, checked ? "checked" : "open")) });
  forgetPictures();
  // As on a desk: the page and its explanation beside each other.
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("createImageBitmap", async () => ({ width: 850, height: 1100, close() {} }));
  HTMLCanvasElement.prototype.getContext = (() => null) as never;
  const student = studentReturn();
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    const at = path.split("?")[0]!.replace("/api/returns/r_1", "");
    if (body || init.method !== "GET") sent.push({ method: init.method!, path: at, body });
    if (/^\/forms\/\w+\/\d+$/.test(at)) {
      pictures.push(path);
      return new Response("png");
    }
    const reply: Answer =
      at === "/forms" ? { status: 200, body: forms }
      : at === "/forms/checked" && init.method === "PUT" ? confirm(body.items, body.checked)
      : at === "/forms/checked" ? { status: 204, body: undefined }
      : at === "/forms/explanation" ? { status: 200, body: { ...forms, explanation: { text: body.text ?? "The draft.", own: body.text !== null } } }
      : at === "/documents" ? { status: 200, body: { documents: [{ id: W2, kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes }] } }
      : at === "/return-questions" ? { status: 200, body: { revision: "", questions: [], elsewhere: [], problems: [] } }
      : at === "/interview" ? { status: 200, body: student.interview() }
      : refused("not_found", 404);
    return new Response(reply.status === 204 ? null : JSON.stringify(reply.body), { status: reply.status });
  });
});

const APP = { version: "0", workspace: "~", years: [{ year: 2025, status: "filing" as const, checkup: true, goal: "file" as const }] };
function Routed() {
  const route = parseRoute(useHash());
  return route.page === "forms" ? <FormsPage id={route.id} cell={route.cell} goal={route.goal} /> : <p>elsewhere</p>;
}
const show = async (name: string | FormsView, at = "", language: Language = "en") => {
  forms = typeof name === "string" ? view(name) : name;
  window.history.replaceState(null, "", `#/returns/r_1/forms${at && `/${at}`}`);
  const shown = render(
    <LanguageProvider language={language}>
      <AppProvider app={APP} choice={language} setChoice={async () => {}}>
        <main><Routed /></main>
      </AppProvider>
    </LanguageProvider>,
  );
  await waitFor(() => expect(screen.queryByText(say(language)("forms.loading"))).toBeNull());
  return shown;
};
/** jsdom tells of a new address later; here the page has it at once. */
const go = (at: string) =>
  act(() => {
    window.history.replaceState(null, "", `#/returns/r_1/forms${at && `/${at}`}`);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
const at = () => window.location.hash.replace("#/returns/r_1/forms", "").slice(1);
const h1 = () => screen.getByRole("heading", { level: 1 });
const button = (key: MessageKey) => screen.getByRole("button", { name: en(key) });
/** A confirmation counts only once the place has been on the screen for a moment. */
const settle = () => act(() => new Promise((done) => setTimeout(done, 320)));
const clean = async (container: HTMLElement, name: string) => {
  const { violations } = await axe.run(container, { rules: { region: { enabled: false } } });
  expect(violations.map((v) => `${name} ${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};
/** No code of the server, no hole in a sentence, and no verdict. The pages of our own are English as they are printed. */
const readable = (container: HTMLElement, name: string) => {
  const copy = container.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("article, [lang=en]").forEach((own) => own.remove());
  expect(copy.textContent, name).not.toMatch(/\{\w+\}|undefined|\[object|NaN|\b[a-z]+_[a-z_]+\b/);
  expect(copy.textContent, name).not.toMatch(/\b(correct|correctly|complete|ready to file)\b(?! it)|正确|可以提交/i);
};

test.each(LANGUAGES.flatMap((language) => VIEWS.map((name) => [language, name] as const)))("in %s, every place of %s has words", async (language, name) => {
  const { container } = await show(name, "", language);
  readable(container, name);
  await clean(container, name);
  const now = forms;
  const kinds = new Set<string>();
  const places = [
    ...now.sheets.flatMap(({ key }) => [key, addressOf(key, WORDS), ...now.cells[key]!.map(({ line }) => addressOf(key, line)), ...(now.blanks[key] ?? []).map(({ line }) => addressOf(key, line))]),
    ...now.statements.map(({ code }) => addressOf(code, "text")),
  ].filter((one) => find(now, stopsOf(now), one));
  for (const place of places) {
    go(place);
    expect(document.querySelector("[data-paper]")?.getAttribute("data-paper")?.split(" ")[0] ?? place).toBe(place.endsWith(".text") ? place : place.split(".")[0]);
    readable(container, `${name} ${place}`);
    expect(h1().textContent, place).toBeTruthy();
    const wrong = screen.queryByRole("button", { name: say(language)("forms.not_right") });
    if (wrong) {
      fireEvent.click(wrong);
      readable(container, `${name} ${place}, to correct`);
    }
    // One of each kind of page is enough for its structure.
    const target = find(now, stopsOf(now), place)!;
    const kind = target.kind === "stop" ? `${target.stop.state} ${target.cell?.source.kind ?? target.stop.pages.length}` : target.kind;
    if (!kinds.has(kind)) await clean(container, `${name} ${place}`);
    kinds.add(kind);
  }
}, 120_000);

test("the stops follow the paper, and a sum is no item", () => {
  for (const name of VIEWS) {
    const now = view(name);
    const stops = stopsOf(now);
    expect(new Set(stops.map((stop) => stop.at)).size, name).toBe(stops.length);
    // Every place that waits for a look is confirmed at exactly one stop.
    const left = stops.flatMap(leftAt).map(({ sheet, line }) => addressOf(sheet, line));
    const open = [
      ...Object.entries(now.cells).flatMap(([sheet, cells]) => cells.filter(({ state }) => state === "open" || state === "changed").map(({ line }) => addressOf(sheet, line))),
      ...new Set(now.statements.filter(({ state }) => state === "open" || state === "changed").map(({ code }) => addressOf(code, "text"))),
    ];
    expect([...left].sort(), name).toEqual([...open].sort());
    for (const { key } of now.sheets) {
      const amounts = stops.filter((stop) => stop.sheet === key && stop.cells.length === 1 && !stop.at.endsWith(`.${WORDS}`)).map((stop) => stop.cells[0]!);
      for (const [i, cell] of amounts.entries()) if (i > 0) expect(onPaper(amounts[i - 1]!, cell), `${name} ${key} ${cell.line}`).toBeLessThanOrEqual(0);
    }
    for (const cell of Object.values(now.cells).flat()) if (cell.state === "waits") expect(waitsFor(now, cell).length, `${name} ${cell.line}`).toBeGreaterThan(0);
  }
  expect(nextLeft(stopsOf(view("forms_new_checked")))).toBeUndefined();
});

test("the frame has the place that the server gave", async () => {
  await show("forms_new_changed", "f1040.25a");
  const frame = await waitFor(() => {
    const one = document.querySelector<HTMLElement>("[data-chosen]");
    expect(one).toBeTruthy();
    return one!;
  });
  const { left, top, width, height } = forms.cells.f1040!.find(({ line }) => line === "25a")!.rects[0]!;
  expect([frame.style.left, frame.style.top, frame.style.width, frame.style.height].map((share) => parseFloat(share) / 100)).toEqual([left, top, width, height].map((share) => expect.closeTo(share, 6)));
  expect(document.querySelectorAll("[data-chosen]")).toHaveLength(1);
  await waitFor(() => expect(pictures).toHaveLength(1));
  expect(pictures[0]).toContain(`/forms/f1040/2?goal=file&figures=${forms.figures}`);
});

test("a whole return is checked with the Enter key alone, and no picture is fetched again for it", async () => {
  const user = userEvent.setup();
  await show("forms_compare", "f1040.1a");
  const items = forms.progress.items;
  for (let n = 0; n < items + 2 && at(); n++) {
    await settle();
    act(() => h1().focus());
    await user.keyboard("{Enter}");
    await settle();
  }
  expect(at()).toBe("");
  expect(document.querySelector("main")).toHaveTextContent("You have checked every item. TaxFill found nothing that does not fit.");
  const put = sent.filter(({ path }) => path === "/forms/checked");
  expect(put.flatMap(({ body }) => body.items as Item[])).toHaveLength(items);
  expect(put.every(({ body }) => body.checked === true && body.goal === "compare" && typeof body.revision === "string")).toBe(true);
  expect(new Set(pictures).size).toBe(pictures.length);
});

test("the arrows go from place to place and confirm nothing, Escape goes to the list and to all forms", async () => {
  const user = userEvent.setup();
  await show("forms_compare", "f1040.1a");
  act(() => h1().focus());
  await user.keyboard("{ArrowDown}");
  const second = at();
  expect(second).not.toBe("f1040.1a");
  act(() => h1().focus());
  await user.keyboard("{ArrowUp}");
  expect(at()).toBe("f1040.1a");
  act(() => h1().focus());
  await user.keyboard("{Escape}");
  expect(at()).toBe("f1040");
  act(() => h1().focus());
  await user.keyboard("{Escape}");
  expect(at()).toBe("");
  expect(sent).toEqual([]);
});

test("a click meant for the place before does not confirm the next", async () => {
  await show("forms_compare", "f1040.1a");
  fireEvent.click(button("forms.match"));
  expect(sent).toEqual([]);
  await settle();
  fireEvent.click(button("forms.match"), { detail: 2 });
  expect(sent).toEqual([]);
  fireEvent.click(button("forms.match"), { detail: 1 });
  await waitFor(() => expect(sent).toHaveLength(1));
});

test("what has changed shows both amounts and why, and is asked again", async () => {
  await show("forms_new_changed", "f1040.25a");
  const note = screen.getByRole("heading", { name: en("forms.changed.title") }).parentElement!;
  expect(note).toHaveTextContent("$6,800");
  expect(note).toHaveTextContent("$6,900");
  await screen.findAllByRole("link", { name: /Example Systems/ });
  await settle();
  fireEvent.click(screen.getByRole("button", { name: en("forms.match.last") }));
  await waitFor(() => expect(at()).toBe(""));
  expect(sent[0]!.body.items).toEqual([{ sheet: "f1040", line: "25a" }]);
});

test("what does not fit says so and cannot be confirmed", async () => {
  const broken = marked(view("forms_compare"), [{ sheet: "f1040", line: "1a" }], "failed");
  broken.checks[0]!.status = "FAIL";
  broken.progress.failed = 1;
  const { container } = await show(broken, "f1040.1a");
  expect(screen.getByRole("heading", { name: en("forms.failed.here") })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: en("forms.match") })).toBeNull();
  await clean(container, "failed");
  await settle();
  act(() => h1().focus());
  await userEvent.keyboard("{Enter}");
  expect(sent).toEqual([]);
  go("");
  expect(document.querySelector("main")).not.toHaveTextContent("found nothing that does not fit");
});

test("something changed elsewhere: nothing is confirmed, and the page says that it has new forms", async () => {
  await show("forms_compare", "f1040.1a");
  confirm = () => refused("changed_elsewhere");
  await settle();
  fireEvent.click(button("forms.match"));
  expect(await screen.findByText(en("forms.changed_elsewhere"))).toBeInTheDocument();
  expect(at()).toBe("f1040.1a");
  expect(button("forms.match")).toBeInTheDocument();
});

test("a refusal stays with its place, and nothing counts as looked at", async () => {
  await show("forms_compare", "f1040.1a");
  confirm = () => refused("internal", 500);
  await settle();
  fireEvent.click(button("forms.match"));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(at()).toBe("f1040.1a");
  expect(screen.getByText(en("forms.progress", { done: 0, total: 5 }))).toBeInTheDocument();
});

test("the words of a sheet are all shown before one click confirms them, and it can be taken back", async () => {
  await show("forms_nonresident", "sched_oi.words");
  const words = forms.cells.sched_oi!.filter(({ kind }) => kind === "text" || kind === "box");
  for (const { kind, value } of words) if (kind === "text") expect(document.querySelector("main")).toHaveTextContent(String(value));
  await settle();
  fireEvent.click(button("forms.match.all"));
  await waitFor(() => expect(at()).not.toBe("sched_oi.words"));
  expect((sent[0]!.body.items as Item[]).map(({ line }) => line).sort()).toEqual(words.map(({ line }) => line).sort());
  go("sched_oi.words");
  fireEvent.click(button("forms.undo"));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]!.body.checked).toBe(false);
});

test("after a correction the same place comes back, with the amount before and now", async () => {
  await show("forms_new_changed", "f1040.25a");
  fireEvent.click(button("forms.not_right"));
  const box = screen.getByRole("heading", { name: en("forms.wrong.title") }).parentElement!;
  fireEvent.click(within(box).getByRole("link", { name: /Example Systems/ }));
  await screen.findByText("elsewhere");
  const cell = forms.cells.f1040!.find(({ line }) => line === "25a")!;
  cell.value = "7000.00";
  forms.figures = "another";
  go("");
  expect(await screen.findByText(en("forms.back.title"))).toBeInTheDocument();
  expect(at()).toBe("f1040.25a");
  expect(screen.getByText(en("forms.back.changed", { before: "$6,900", now: "$7,000" }))).toBeInTheDocument();
});

test("the question behind the button is about what the amount rests on", async () => {
  // 47,000 is on no paper: the W-2 has 52,000, of which a treaty exempts 5,000.
  await show("forms_nonresident", "f1040nr.1a");
  expect(screen.getByText(en("forms.ask.worked"))).toBeInTheDocument();
  go("f1040nr.25a");
  expect(screen.getByText(en("forms.ask.document"))).toBeInTheDocument();
});

test("an empty place says when it is filled in, and in a comparison that it stays empty", async () => {
  for (const [name, list, place] of [["forms_new", "forms.lines.personal", "forms.blank.personal"], ["forms_compare", "forms.lines.not_filed", "forms.blank.not_filed"]] as const) {
    const { unmount } = await show(name, "f1040");
    expect(screen.getByText(en(list))).toBeInTheDocument();
    go("f1040.identifying_number");
    expect(screen.getByText(en(place))).toBeInTheDocument();
    expect(screen.queryAllByRole("link", { name: en("forms.export") })).toHaveLength(name === "forms_new" ? 1 : 0);
    unmount();
  }
});

test("Part II is a text of the person, and the draft can come back", async () => {
  await show("forms_amend", "f1040x.explanation");
  fireEvent.click(button("forms.part2.edit"));
  const field = screen.getByRole("textbox");
  await userEvent.clear(field);
  await userEvent.type(field, "I left out a form.");
  fireEvent.click(button("forms.part2.save"));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]!.body.text).toBe("I left out a form.");
  fireEvent.click(await screen.findByRole("button", { name: en("forms.part2.draft") }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]!.body.text).toBeNull();
});

test("a place that is no longer on the forms is said, and leads nowhere wrong", async () => {
  await show("forms_new", "f1040.nothing");
  expect(screen.getByText(en("forms.gone"))).toBeInTheDocument();
  expect(h1()).toHaveTextContent(en("nav.forms"));
});

test("a review that cannot be read is forgotten only when the person says so", async () => {
  const usual = fetch;
  let damaged = true;
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    if (init.method === "DELETE") damaged = false;
    if (damaged && path.endsWith("/forms")) return new Response(JSON.stringify(refused("review_damaged").body), { status: 409 });
    return usual(path, init);
  });
  await show("forms_new");
  expect(sent).toEqual([]);
  fireEvent.click(button("forms.damaged.action"));
  expect(await screen.findByRole("heading", { name: en("forms.sheets") })).toBeInTheDocument();
  expect(sent.map(({ method, path }) => `${method} ${path}`)).toEqual(["DELETE /forms/checked"]);
});

test("every state, source and check that the server knows has words of its own", () => {
  for (const language of LANGUAGES) {
    const t = say(language);
    const now = view("forms_new");
    const f = makeFacts(makeWords(t, language === "zh" ? "zh-CN" : "en", { id: "r_1", year: 2025, documents: [] }), now, { documents: [] as TaxDocument[], answers: [] as ReturnQuestion[] });
    for (const part of codes.checks.part) {
      expect(`check.${part}` in catalog).toBe(true);
      expect(f.check({ part, form: "f1040x", lines: ["1"], relation: part === "relations" ? "1 == 1.original + 1.net_change" : "8 == sched_1.10", status: "FAIL" }), part).not.toMatch(/original|net_change|sched_1/);
      expect(f.unchecked({ part, form: "f1040", lines: ["8"], relation: part === "relations" ? "14 == 12e + 13a" : "8 == sched_1.10", status: "SKIPPED" }), part).not.toMatch(/sched_1|==/);
    }
    for (const state of codes.states) expect(translate(language, `cell_state.${state}` as MessageKey)).toBeTruthy();
  }
});

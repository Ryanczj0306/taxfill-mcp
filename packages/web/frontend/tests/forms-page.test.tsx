import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, onTestFinished, test, vi } from "vitest";
import { AppProvider } from "../src/app-context";
import { penPlaces } from "../src/components/export/hand";
import { makeWords } from "../src/components/checkup/words";
import { Notes } from "../src/components/forms/explain";
import { makeFacts } from "../src/components/forms/facts";
import { addressOf, find, leftAt, nextLeft, onPaper, stopsOf, waitsFor, WORDS } from "../src/components/forms/order";
import { SheetList } from "../src/components/forms/panels";
import { forgetPictures, Paper } from "../src/components/forms/picture";
import { readingOf } from "../src/components/forms/reading";
import { LanguageProvider, translate, type MessageKey, type Params } from "../src/i18n";
import { en as catalog } from "../src/i18n/en";
import type { Language } from "../src/lib/api";
import type { Cell, CheckState, FormsView, Item } from "../src/lib/forms";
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
const ACCOUNT = { id: "d_0000000000000004", kind: "Foreign bank interest", owner: "taxpayer", payer: "Example Bank of Hangzhou", boxes: { country: "CN", currency: "CNY", interest: "7129.00" } };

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
      : at === "/documents" ? { status: 200, body: { documents: [{ id: W2, kind: "W-2", owner: "taxpayer", payer: "Example Systems", boxes }, ACCOUNT] } }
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
/** The page's clock goes on only when it is told to: a slow computer takes longer than that moment from one line to the next. */
const still = () => {
  let now = performance.now();
  const clock = vi.spyOn(performance, "now").mockImplementation(() => now);
  onTestFinished(() => clock.mockRestore());
  return () => void (now += 320);
};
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

test("pictures are kept for one packet, as many as fit, until a return is deleted", async () => {
  const now = view("forms_new");
  const look = async (figures: string, page = 1) => {
    const { unmount } = render(<Paper id="r_1" view={{ ...now, figures }} sheet="f1040" page={page} chosen={[]} fit="page" onPick={() => {}} onState={() => {}} />);
    await act(async () => {});
    unmount();
    return pictures.length;
  };
  expect([await look("one"), await look("one")]).toEqual([1, 1]);
  expect([await look("two"), await look("one")]).toEqual([2, 3]);
  for (let page = 2; page <= 17; page++) await look("one", page);
  expect([pictures.length, await look("one", 17), await look("one")]).toEqual([19, 19, 20]);
  forgetPictures();
  expect(await look("one")).toBe(21);
});

/** Pictures that come when the test says so, each as wide as its page number says. */
const slowPictures = () => {
  const usual = fetch;
  const waiting = new Map<string, () => void>();
  vi.stubGlobal("fetch", (path: string, init: RequestInit) => {
    const page = /\/forms\/f1040\/(\d+)\?.*figures=(\w+)/.exec(path);
    return page ? new Promise((done) => waiting.set(`${page[2]} ${page[1]}`, () => done(new Response(page[1])))) : usual(path, init);
  });
  vi.stubGlobal("createImageBitmap", async (blob: Blob) => ({ width: Number(await new Response(blob).text()) * 100, height: 1100, close() {} }));
  const canvas = () => document.querySelector<HTMLCanvasElement>("[data-paper] canvas")!;
  const come = async (name: string) => {
    await waitFor(() => expect(waiting.has(name)).toBe(true));
    await act(async () => {
      waiting.get(name)!();
      await new Promise((done) => setTimeout(done, 20));
    });
  };
  return { canvas, come };
};

test("a picture that comes late is not drawn over the next page", async () => {
  const { canvas, come } = slowPictures();
  await show("forms_compare", "f1040.1a");
  go("f1040.25a");
  await come(`${forms.figures} 2`);
  expect(canvas().width).toBe(200);
  await come(`${forms.figures} 1`);
  expect(canvas().width).toBe(200);
  expect(document.querySelector("[data-paper]")).toHaveAttribute("data-shown", "true");
});

test("amounts that are out of date are paler until the new picture is there", async () => {
  const { canvas, come } = slowPictures();
  await show("forms_compare", "f1040.1a");
  await come(`${forms.figures} 1`);
  expect(canvas()).not.toHaveClass("opacity-50");
  confirm = () => {
    forms.figures = "another";
    return refused("changed_elsewhere");
  };
  await settle();
  fireEvent.click(button("forms.match"));
  await waitFor(() => expect(document.querySelector("[data-paper]")).toHaveAttribute("data-shown", "false"));
  expect(canvas()).toHaveClass("opacity-50");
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
  expect(screen.getByRole("heading", { name: en("forms.done.open", { count: forms.questions_open }) })).toBeInTheDocument();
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
  const later = still();
  await show("forms_compare", "f1040.1a");
  fireEvent.click(button("forms.match"));
  expect(sent).toEqual([]);
  later();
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

test("after new forms, another amount at the same place counts as just come", async () => {
  const later = still();
  await show("forms_compare", "f1040.1a");
  confirm = () => {
    forms.cells.f1040!.find(({ line }) => line === "1a")!.value = "99999.00";
    forms.figures = "another";
    return refused("changed_elsewhere");
  };
  later();
  fireEvent.click(button("forms.match"));
  await screen.findByText("$99,999", { selector: "header p" });
  expect(document.activeElement).toContainElement(screen.getByText(en("forms.changed_elsewhere")));
  fireEvent.click(button("forms.match"));
  expect(sent).toHaveLength(1);
});

test("a key that is held down confirms nothing", async () => {
  await show("forms_compare", "f1040.1a");
  await settle();
  fireEvent.keyDown(h1(), { key: "Enter", repeat: true });
  expect(sent).toEqual([]);
  fireEvent.keyDown(h1(), { key: "Enter" });
  await waitFor(() => expect(sent).toHaveLength(1));
});

test("a sheet with an amount that does not fit is not called done", async () => {
  const all = view("forms_new_checked");
  const broken = marked(all, [{ sheet: "f8959", line: all.cells.f8959!.find(({ state }) => state === "checked" || state === "follows")!.line }], "failed");
  broken.progress.failed = 1;
  await show(broken);
  const row = screen.getByRole("link", { name: /Form 8959/ });
  expect(row).toHaveTextContent(en("forms.sheet.failed", { count: 1 }));
  expect(row).not.toHaveTextContent(en("forms.sheet.done"));
  expect(row).not.toHaveTextContent(en("forms.sheet.nothing"));
  expect(screen.queryByRole("heading", { name: en("forms.done.title") })).toBeNull();
});

test("Escape closes what was opened to correct something, and only then leaves the place", async () => {
  await show("forms_compare", "f1040.1a");
  fireEvent.click(button("forms.not_right"));
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("heading", { name: en("forms.wrong.title") })).toBeNull();
  expect(button("forms.not_right")).toHaveFocus();
  expect(at()).toBe("f1040.1a");
});

test("on a phone the place in the strip is what the page is called, with its value", async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  await show("forms_nonresident", "sched_oi.e");
  const cell = forms.cells.sched_oi!.find(({ line }) => line === "e")!;
  expect(document.querySelector("header")).toHaveTextContent(String(cell.value));
  expect(h1()).not.toHaveTextContent(en("forms.words.title", { form: "Schedule OI" }));
  expect(screen.getByRole("heading", { level: 2, name: en("forms.words.title", { form: "Schedule OI" }) })).toBeInTheDocument();
  expect(document.querySelector('[data-line="e"]')).toBeNull();
});

test("the parts of a cost stand beside the row of its own sale, and the page says that a list has to go with it", async () => {
  for (const [place, cost] of [["f8949.short_term.1.row01.g", "$2,010"], ["f8949_2.short_term.1.row01.e", "$21,000"]] as const) {
    const { unmount } = await show("forms_shares", place);
    const main = screen.getByRole("main").textContent!;
    expect(main).toContain(`is ${cost} here`);
    expect(main).not.toContain(`is ${cost === "$2,010" ? "$21,000" : "$2,010"} here`);
    unmount();
  }
  // The number of shares is no money.
  const { unmount } = await show("forms_shares", "f8949.short_term.1.row01.g");
  const asked = screen.getByRole("link", { name: new RegExp(en("q.replacement_shares.name")) });
  expect(asked.parentElement!.parentElement!.textContent!.endsWith(`${en("q.replacement_shares.name")}${en("lots.lot", { day: "May 20, 2025", shares: "1" })}`)).toBe(true);
  unmount();
  await show("forms_shares");
  expect(screen.getByRole("main")).toHaveTextContent(en("by_hand.list_of_lots", { boxes: "B" }));
});

test.each(LANGUAGES)("in %s, interest from abroad is shown in its own currency, with its rate beside the row of the same bank", async (language) => {
  await show("forms_savings", "sched_b.interest_1.amount", language);
  const main = screen.getByRole("main").textContent!;
  expect(main).toContain("7,129.00 CNY");
  expect(main).not.toContain("$7,129");
  expect(main).toContain("7.129");
  expect(main).not.toContain("87.133"); // the other bank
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

test("words that are being typed are not confirmed, and are not lost without a question", async () => {
  await show("forms_amend", "f1040x.explanation");
  fireEvent.click(button("forms.part2.edit"));
  await userEvent.type(screen.getByRole("textbox"), " More.");
  expect(screen.queryByRole("button", { name: en("forms.match") })).toBeNull();
  const closing = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(closing);
  expect(closing.defaultPrevented).toBe(true);
  act(() => {
    window.history.pushState(null, "", "#/returns/r_1/forms");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  expect(await screen.findByText(en("forms.leave.body"))).toBeInTheDocument();
  expect(at()).toBe("f1040x.explanation");
  expect((screen.getByRole("textbox", { hidden: true }) as HTMLTextAreaElement).value).toMatch(/More\.$/);
});

test("words that are being typed stay when the window becomes narrower or wider, and are gone at another place", async () => {
  let wide = true;
  const heard = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({
    get matches() { return wide; },
    addEventListener: (_: string, tell: () => void) => heard.add(tell),
    removeEventListener: (_: string, tell: () => void) => heard.delete(tell),
  }));
  await show("forms_amend", "f1040x.explanation");
  fireEvent.click(button("forms.part2.edit"));
  await userEvent.type(screen.getByRole("textbox"), " More.");
  for (const now of [false, true]) {
    act(() => {
      wide = now;
      heard.forEach((tell) => tell());
    });
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toMatch(/More\.$/);
  }
  go("f1040x");
  go("f1040x.explanation");
  expect(screen.queryByRole("textbox")).toBeNull();
});

const facts = (language: Language, now: FormsView) => makeFacts(makeWords(say(language), language === "zh" ? "zh-CN" : "en", { id: "r_1", year: now.year, documents: [] }), now, []);

test.each(LANGUAGES)("the lower limit of a married head of household is explained at its line when the tax is the same (%s)", (language) => {
  const now = view("forms_new");
  for (const [code, sheet, line, other] of [
    ["investment_tax_limit_while_married_same_tax", "f8960", "14", "12"],
    ["medicare_tax_limit_while_married_same_tax", "f8959", "5", "4"],
  ] as const) {
    now.notes = [{ code, params: {} }];
    const f = facts(language, now);
    const { container, rerender, unmount } = render(<Notes f={f} sheet={sheet} lines={[line]} />);
    expect(container).toHaveTextContent("$125,000");
    expect(container).toHaveTextContent("$200,000");
    expect(container).not.toHaveTextContent(/[{}]/);
    rerender(<Notes f={f} sheet={sheet} lines={[other]} />);
    expect(container).toBeEmptyDOMElement();
    unmount();
  }
});

test("beside the English that is printed, the Chinese page says what it means", () => {
  for (const name of VIEWS) {
    const now = view(name);
    const f = facts("zh", now);
    const lines = [...now.statements.flatMap(({ text }) => text), ...(now.explanation?.own === false ? [now.explanation.text] : [])].flatMap((text) => text.split("\n"));
    const reason = now.answers["taxpayer.change_reason"];
    for (const line of lines.filter((text) => text.trim() && text !== reason)) expect(readingOf(f, line), `${name}: ${line}`).toMatch(/\p{Script=Han}/u);
  }
});

test("why the return of somebody with shares from an employer changes, in the words of the page", () => {
  const f = facts("zh", view("forms_compare"));
  expect(readingOf(f, "I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. My cost is $12,000, of which $12,000 was taxed as pay. The attached statement explains it sale by sale."))
    .toBe(translate("zh", "aid.why.share_cost", { before: "$0", after: "$12,000", amount: "$12,000" }));
  expect(readingOf(f, "I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. My cost is $2,200, of which $1,800 was taxed as pay and $400 is the loss of another sale (wash sale, section 1091). The attached statement explains it sale by sale."))
    .toBe(translate("zh", "aid.why.share_cost_moved", { before: "$0", after: "$2,200", amount: "$1,800", moved: "$400" }));
  // Nobody was asked whether a loss of an earlier year is in what counts as pay.
  expect(readingOf(f, "I sold shares that I received from my employer. The original return used the cost shown on Form 1099-B, $0. My cost is $3,280. The attached statement explains it sale by sale."))
    .toBe(translate("zh", "aid.why.share_cost_whole", { before: "$0", after: "$3,280" }));
  expect(readingOf(f, "Amount paid, amount taxed as pay, and any loss of a sale in an earlier year (section 1091(d)), together: $3,280.00"))
    .toBe(translate("zh", "aid.shares.together_earlier", { amount: "$3,280.00" }));
  expect(readingOf(f, "Wash sales (section 1091): losses of $400 on shares are not allowed now, because I got other shares of the same company within 30 days before or after the sales. They are in the cost of those other shares. The original return has $0."))
    .toBe(translate("zh", "aid.why.wash_sale", { before: "$0", amount: "$400" }));
  expect(readingOf(f, "Wash sales (section 1091): no loss on my shares is disallowed. The original return has $400."))
    .toBe(translate("zh", "aid.why.wash_sale_none", { before: "$400" }));
  expect(readingOf(f, "Pay of $900 from shares of an employer purchase or option plan is not on a Form W-2 and was left off the original return."))
    .toBe(translate("zh", "aid.why.share_pay", { amount: "$900" }));
  // Where another form was filed, no line is compared, and nothing is said about the original return.
  const sold = "I sold shares that I received from my employer. My cost is";
  const attached = "The attached statement explains it sale by sale.";
  for (const [text, key, params] of [
    [`${sold} $4,200, of which $4,200 was taxed as pay. ${attached}`, "share_cost_new", { after: "$4,200", amount: "$4,200" }],
    [`${sold} $2,200, of which $1,800 was taxed as pay and $400 is the loss of another sale (wash sale, section 1091). ${attached}`, "share_cost_moved_new", { after: "$2,200", amount: "$1,800", moved: "$400" }],
    [`${sold} $3,280. ${attached}`, "share_cost_whole_new", { after: "$3,280" }],
    ["Wash sales (section 1091): losses of $200 on shares are not allowed now, because I got other shares of the same company within 30 days before or after the sales. They are in the cost of those other shares.", "wash_sale_new", { amount: "$200" }],
    ["Wash sales (section 1091): no loss on my shares is disallowed.", "wash_sale_none_new", {}],
    ["Pay of $900 from shares of an employer purchase or option plan is not on a Form W-2. The corrected return includes it.", "share_pay_new", { amount: "$900" }],
  ] as const) expect(readingOf(f, text), text).toBe(translate("zh", `aid.why.${key}`, params));
  const longer = "Because of a wash sale, the time that shares sold before were held counts too (section 1223(3)).";
  expect(readingOf(f, `${longer} 20 of these shares count as held since February 28, 2024.`)).toBe(translate("zh", "aid.shares.held", { count: "20", from: f.day("2024-02-28") }));
  expect(readingOf(f, `${longer} These shares count as held since February 28, 2024.`)).toBe(translate("zh", "aid.shares.held_one", { from: f.day("2024-02-28") }));
});

test("why the return of somebody with a bank abroad changes, in the words of the page", () => {
  const f = facts("zh", view("forms_compare"));
  const wrote = "The corrected return includes it, with Schedule B.";
  for (const [text, meaning] of [
    [`I left out interest of $640 (4,562.56 CNY at 7.129) from a bank account in China. ${wrote}`,
      "我漏报了 $640 的利息（4,562.56 CNY，按汇率 7.129 换算），来自中国的一个银行账户。更正后的报税表包括了这笔利息，并附上 Schedule B。"],
    [`I left out interest of $700 from bank accounts in Hong Kong and Trinidad and Tobago. ${wrote}`,
      `我漏报了 $700 的利息，来自${f.join(["中国香港特别行政区", "特立尼达和多巴哥"])}的几个银行账户。更正后的报税表包括了这笔利息，并附上 Schedule B。`],
    [`I left out interest of $700 from bank accounts outside the United States. ${wrote}`,
      "我漏报了 $700 的利息，来自美国以外的几个银行账户。更正后的报税表包括了这笔利息，并附上 Schedule B。"],
    ["As a U.S. resident I also report interest of $640 from a bank account in India.", "作为美国税务居民，我还要申报 $640 的利息，来自印度的一个银行账户。"],
    ["As U.S. residents we also report interest of $640 from a bank account outside the United States.",
      "作为美国税务居民，我们还要申报 $640 的利息，来自美国以外的一个银行账户。"],
  ] as const) expect(readingOf(f, text), text).toBe(meaning);
  // Which paper is missing is not known; and a row of Schedule B.
  const both = readingOf(f, "Taxable interest: $40 on the original return. My Form 1099-INT and my bank accounts in China and India show $700.");
  expect(both).toBe(translate("zh", "aid.why.papers", {
    what: translate("zh", "line.f1040.2b"), before: "$40", after: "$700", paper: f.join(["Form 1099-INT", `${f.join(["中国", "印度"])}的几个银行账户`]),
  }));
  expect(readingOf(f, "Taxable interest: $0 on the original return. My bank account in China shows $640.")).toContain("中国的一个银行账户");
  expect(readingOf(f, "Schedule B, line 1, Example Bank (China): $0 on the original return. It should be $640."))
    .toBe("Schedule B 第 1 行，Example Bank (China)：原来的报税表上是 $0，应该是 $640。");
  expect(readingOf(f, "Schedule B, line 1: $0 on the original return. It should be $640.")).toBe("Schedule B 第 1 行：原来的报税表上是 $0，应该是 $640。");
});

test("the name of a bank stays as it is on the paper, and each rate stays with its amount", () => {
  const f = facts("zh", view("forms_compare"));
  for (const bank of ["Bank of China (China)", "Industrial and Commercial Bank of China (China)", "State Bank of India (India)", "Bank of America"])
    expect(readingOf(f, `Schedule B, line 1, ${bank}: $0 on the original return. It should be $640.`))
      .toBe(`Schedule B 第 1 行，${bank}：原来的报税表上是 $0，应该是 $640。`);
  expect(readingOf(f, "I left out interest of $651 (4,562.56 CNY at 7.129; 1,000.00 INR at 87.133) from bank accounts in China and India. The corrected return includes it, with Schedule B."))
    .toContain("（4,562.56 CNY，按汇率 7.129 换算；1,000.00 INR，按汇率 87.133 换算）");
});

test("where the form takes the smaller of several amounts, the page does not say copied", async () => {
  const now = view("forms_compare");
  const cell = now.cells.f1040!.find(({ line }) => line === "16")!;
  cell.source = { kind: "calculation", op: "copy", inputs: [{ form: "f1040", line: "14" }, { form: "f1040", line: "15" }], citations: [] } as unknown as typeof cell.source;
  now.checks.push({ part: "relations", form: "f1040", lines: ["16"], relation: "16 == min(16, 14, 15)", status: "PASS" } as unknown as (typeof now.checks)[number]);
  await show(now, "f1040.16");
  expect(document.querySelector("main")).toHaveTextContent(en("op.smaller_of"));
  expect(document.querySelector("main")).not.toHaveTextContent(en("op.copy"));
  expect(document.querySelector("main")).not.toHaveTextContent("(16, 14, 15)");
});

test("pay that a treaty exempts is named beside the line it is missing from", () => {
  const now = view("forms_nonresident");
  const cell = now.cells.f1040nr!.find(({ line }) => line === "1a")!;
  expect(facts("en", now).about("f1040nr", cell)).toContain("$5,000");
  expect(facts("zh", now).called("f1040nr", "1a")).toBe(translate("zh", "line.any.1a.less_treaty"));
});

test("the letters of one sale each say what they stand for", () => {
  const now = view("forms_compare");
  const place = { ...now.cells.f1040![0]!, line: "long_term.1.row01.f", kind: "text" as const, value: "BW" };
  now.sheets.push({ ...now.sheets[0]!, key: "f8949", form: "f8949" });
  for (const language of LANGUAGES) {
    const t = say(language);
    const about = (value: string) => facts(language, now).about("f8949", { ...place, value });
    expect(about("B")).toBe(t("about.f8949.code.b"));
    expect(about("BW")).toContain(t("about.f8949.code.b"));
    expect(about("BW")).toContain(t("about.f8949.code.w"));
    expect(about("BM")).toContain(t("about.f8949.code.m"));
    expect(about("BT")).toContain(t("about.f8949.code.t"));
  }
});

test("a Form 2120 names the people it is for, and where it goes", () => {
  const dependents = [{ name: "Wrenna" }, { name: "Odalric" }];
  for (const language of LANGUAGES) {
    const words = makeWords(say(language), language, { id: "r_1", year: 2025, documents: [], interview: { questions: [{ id: "dependents", value: dependents }], conclusion: {} } as never });
    const said = words.say("by_hand", { code: "form_2120", params: { people: ["dependent_1", "dependent_2"], sequence: "114" } });
    for (const part of ["Wrenna", "Odalric", "114"]) expect(said).toContain(part);
    expect(said).not.toContain("dependent_");
  }
});

test("every empty place for something personal has a name of its own", () => {
  for (const language of LANGUAGES) for (const name of VIEWS) {
    const now = view(name);
    const f = facts(language, now);
    const asked = Object.values(now.blanks).flat().flatMap(({ why, what }) => (why === "personal" && what ? [what] : []));
    const names = [...new Set(asked)].map((what) => f.detail(what));
    expect(new Set(names).size, names.join()).toBe(names.length);
  }
});

test("the second box about a dependent’s home is explained only on the forms that print it", () => {
  const now = view("forms_nonresident");
  const source = { kind: "answer", op: "as_answered", inputs: [], citations: [] };
  const cell = { ...now.cells.f1040nr![0]!, line: "dependent_1.lived_with_you", kind: "box", value: true, source } as unknown as Cell;
  const told = (form: string) => {
    now.sheets[0]!.form = form;
    now.sheets[0]!.key = form;
    now.cells = { [form]: [cell] };
    return facts("en", now).about(form, cell) ?? "";
  };
  expect(told("f1040")).toContain(en("about.dependent.lived_with_you.alone"));
  expect(told("f1040nr")).not.toContain(en("about.dependent.lived_with_you.alone"));
});

test("the boxes of one question and the digits of one number are one thing to do", () => {
  const now = view("forms_new");
  now.goal = "file";
  const at = (line: string) => ({ line, why: "by_hand" as const, what: "school_ein" });
  const digits = Array.from({ length: 9 }, (_, i) => at(`22a.ein.${i + 1}`));
  now.sheets.push({ ...now.sheets[0]!, key: "f8863", form: "f8863" });
  now.cells.f8863 = [];
  now.blanks.f8863 = [...digits, at("22a.q2.yes"), at("22a.q2.no")] as never;
  for (const language of LANGUAGES) {
    const { container, unmount } = render(<SheetList f={facts(language, now)} sheet="f8863" />);
    const rows = [...container.querySelectorAll("li a")].map((a) => a.textContent);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toBe(say(language)("line.f8863.22a.ein.all"));
    expect(rows[1]).toMatch(language === "en" ? /: tick Yes or No$/ : /勾一个$/);
    unmount();
  }
});

test("on the list for the pen a question with two boxes stands once", () => {
  const words = makeWords(en, "en", { id: "r_1", year: 2025, documents: [] });
  const at = ["22a.q2.yes", "22a.q2.no"].map((line) => ({ sheet: "f8863", line, page: 2 }));
  const [place, ...more] = penPlaces(words, { code: "paper_question", params: {}, at });
  expect(more).toEqual([]);
  expect(place!.lines).toHaveLength(1);
  expect(place!.lines[0]).toMatch(/tick Yes or No/);
  // Each statement has its own number for the same detail: Form 8233, line 3, and Form W-8BEN, line 6a.
  const own = (sheet: string) => penPlaces(words, { code: "statement_details", params: {}, at: [{ sheet, line: "foreign_tax_id", page: null }] })[0]!.lines[0];
  expect(own("treaty_wages")).toMatch(/\(3\)/);
  expect(own("treaty_rates")).toMatch(/\(6a\)/);
});

test("months claimed under a treaty are read back in words", () => {
  const now = view("forms_nonresident");
  const rows = [{ article: "20", months: 0 }, { article: "21", months: 12 }];
  for (const language of LANGUAGES) {
    now.answers["taxpayer.treaty_months_claimed"] = rows as never;
    const read = facts(language, now).fact({ question: "taxpayer.treaty_months_claimed" }, {}).value;
    expect(read).toContain(say(language)("paper.months_for", { which: "20" }));
    expect(read).toMatch(/0/);
    expect(read).toMatch(/12/);
  }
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
    const f = makeFacts(makeWords(t, language === "zh" ? "zh-CN" : "en", { id: "r_1", year: 2025, documents: [] }), now, []);
    for (const part of codes.checks.part) {
      expect(`check.${part}` in catalog).toBe(true);
      expect(f.check({ part, form: "f1040x", lines: ["1"], relation: part === "relations" ? "1 == 1.original + 1.net_change" : "8 == sched_1.10", status: "FAIL" }), part).not.toMatch(/original|net_change|sched_1/);
      expect(f.unchecked({ part, form: "f1040", lines: ["8"], relation: part === "relations" ? "14 == 12e + 13a" : "8 == sched_1.10", status: "SKIPPED" }), part).not.toMatch(/sched_1|==/);
    }
    for (const state of codes.states) expect(translate(language, `cell_state.${state}` as MessageKey)).toBeTruthy();
  }
});

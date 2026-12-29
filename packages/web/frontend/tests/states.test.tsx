import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { translate, type MessageKey, type Params } from "../src/i18n";
import type { Language } from "../src/lib/api";
import { openSession } from "../src/lib/session";
import type { StatesView } from "../src/lib/states";
import BACKEND from "./backend.fixture.json";
import ROUTES from "./states-routes.fixture.json";

const VIEWS = ROUTES as unknown as Record<keyof typeof ROUTES, StatesView>;
let language: Language;
let view: StatesView;
let sent: { method: string; path: string; body: Record<string, unknown> }[];
let reply: Record<string, () => Response>;
const say = (key: MessageKey, params?: Params) => translate(language, key, params);
const refused = (status: number, code: string, params: object = {}) => new Response(JSON.stringify({ error: { code, params } }), { status });

beforeEach(() => {
  language = "en";
  view = VIEWS.california;
  sent = [];
  reply = {};
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const at = path.replace("/api/returns/r_1", "");
    if (init.method !== "GET") sent.push({ method: init.method!, path: at, body: JSON.parse((init.body as string) ?? "{}") });
    if (reply[at]) return reply[at]!();
    const plain: Record<string, unknown> = {
      "/api/app": { version: "0", workspace: "~/w", years: [{ year: 2025, status: "filing", checkup: true, goal: "file" }] },
      "/api/settings": { language },
      "/api/document-kinds": BACKEND.document_kinds,
      "/api/returns": [{ id: "r_1", year: 2025, return_id: "default", kind: "new", stage: "empty", exported: null, outdated: false, documents: 1, updated: null }],
      "/states": view,
      "/state-answers": view,
    };
    return at in plain ? new Response(JSON.stringify(plain[at])) : refused(404, "not_found");
  });
});
const open = async () => {
  window.history.replaceState(null, "", "/#/returns/r_1/state");
  const page = render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1, name: say("nav.states") });
  await waitFor(() => expect(screen.queryByText(say("common.loading"))).toBeNull());
  return page;
};
const RAW = /\{\w+\}|\b[a-z]+_[a-z_]+\b|undefined|\bnull\b|NaN|\[object/;
const clean = async () => {
  const text = document.querySelector("main")!.textContent!;
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(/\bcorrect\b|ready to file|正确|可以提交/i);
  const { violations } = await axe.run(document.body, { rules: { "color-contrast": { enabled: false } } });
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
};

test("every answer of the server is shown in both languages, without a code", async () => {
  for (language of ["en", "zh"] as const)
    for (view of Object.values(VIEWS)) {
      const page = await open();
      const fold = screen.queryByRole("button", { name: new RegExp(say("st.lines")) });
      if (fold) await userEvent.click(fold);
      await clean();
      page.unmount();
    }
}, 60_000);

test("the result, the day and the way to file", async () => {
  await open();
  expect(screen.getByText(say("st.head.refund", { state: "California", amount: "$685" }))).toBeVisible();
  expect(screen.getByText(/was due on Apr 15, 2026/)).toBeVisible();
  expect(screen.getByRole("link", { name: /ftb\.ca\.gov/ })).toHaveAttribute("href", "https://www.ftb.ca.gov/file/ways-to-file/online/index.html");
  await userEvent.click(screen.getByRole("button", { name: new RegExp(say("st.lines")) }));
  const tax = screen.getByText(say("st.l.form540.31")).closest("li")!;
  expect(tax).toHaveTextContent("$2,368");
  expect(within(tax).getAllByRole("link")[0]).toHaveAttribute("href", expect.stringContaining("ftb.ca.gov"));
});

test("what is not covered shows no amount and no draft", async () => {
  view = VIEWS.california_ticked;
  await open();
  expect(screen.getByText(say("st.head.outside"))).toBeVisible();
  expect(screen.getByText(say("st.p.state_item_not_covered", { item: say("st.item.health_savings") }))).toBeVisible();
  expect(screen.queryByRole("button", { name: say("st.draft.action") })).toBeNull();
  expect(screen.getByText(say("st.head.outside")).parentElement).not.toHaveTextContent("$");
});

test("answers go out in the server's form", async () => {
  view = VIEWS.california_open;
  await open();
  const last = () => sent.at(-1)!.body;
  await userEvent.click(within(screen.getByRole("group", { name: say("st.q.health_coverage") })).getByRole("radio", { name: say("st.yes") }));
  await waitFor(() => expect(last()).toEqual({ state: "CA", question: "health_coverage", value: true, revision: view.revision }));
  const tax = screen.getByRole("textbox", { name: say("st.q.use_tax") });
  const form = tax.closest("form")!;
  await userEvent.type(tax, "12,50");
  await userEvent.click(within(form).getByRole("button", { name: say("st.save") }));
  expect(within(form).getByText(say("st.money_bad"))).toBeVisible();
  expect(sent).toHaveLength(1);
  await userEvent.clear(tax);
  await userEvent.type(tax, "1,250");
  await userEvent.click(within(form).getByRole("button", { name: say("st.save") }));
  await waitFor(() => expect(last()).toMatchObject({ question: "use_tax", value: "1250.00" }));
  await userEvent.click(screen.getByRole("checkbox", { name: say("st.items_none") }));
  await userEvent.click(within(screen.getByRole("group", { name: say("st.q.state_items") })).getByRole("button", { name: say("st.save") }));
  await waitFor(() => expect(last()).toMatchObject({ question: "state_items", value: [] }));
});

test("an answer that was changed elsewhere is not lost silently", async () => {
  view = VIEWS.california_open;
  reply["/state-answers"] = () => refused(409, "changed_elsewhere");
  await open();
  await userEvent.click(within(screen.getByRole("group", { name: say("st.q.health_coverage") })).getByRole("radio", { name: say("st.no") }));
  expect(await screen.findByRole("alert")).toHaveTextContent(say("st.save_failed"));
  expect(screen.getByRole("button", { name: say("common.retry") })).toBeVisible();
});

test("the blank forms are fetched only after a yes, and then the draft is saved", async () => {
  let have = false;
  const saved = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
  reply["/states/CA/draft"] = () => (have ? new Response("%PDF") : refused(422, "blank_needed", { forms: ["form540", "sched_ca_540"] }));
  reply["/api/blanks"] = () => {
    have = true;
    return new Response(null, { status: 204 });
  };
  await open();
  await userEvent.click(screen.getByRole("button", { name: say("st.draft.action") }));
  expect(await screen.findByText(say("st.blanks.body", { site: "ftb.ca.gov", forms: "Form 540, Schedule CA (540)" }))).toBeVisible();
  expect(sent).toEqual([]);
  await clean();
  await userEvent.click(screen.getByRole("button", { name: say("st.blanks.action") }));
  await waitFor(() => expect(saved).toHaveBeenCalledOnce());
  expect(sent).toEqual([{ method: "POST", path: "/api/blanks", body: { state: "CA", forms: ["form540", "sched_ca_540"], year: 2025 } }]);
  saved.mockRestore();
});

import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/app";
import { en } from "../src/i18n/en";
import { zh } from "../src/i18n/zh";
import type { ReturnRow } from "../src/lib/api";
import { openSession } from "../src/lib/session";
import practice from "./practice.fixture.json";

type Reply = { status?: number; body?: unknown };
type Handler = (body: unknown) => Reply | "down";
let routes: Record<string, Handler>;
let calls: { route: string; body: unknown; headers: Record<string, string> }[];
let rows: ReturnRow[];

const error = (status: number, code: string): Reply => ({ status, body: { error: { code, params: {} } } });
const row = (over: Partial<ReturnRow> = {}): ReturnRow => ({
  id: "r_1",
  year: 2025,
  return_id: "checkup-1",
  kind: "checkup",
  stage: "empty",
  documents: 0,
  updated: "2026-12-20T10:00:00-05:00",
  ...over,
});

beforeEach(() => {
  rows = [];
  calls = [];
  routes = {
    "POST /api/session": () => ({ body: { key: "session-key" } }),
    "GET /api/app": () => ({
      body: {
        version: "0.1.0",
        workspace: "~/taxfill-workspace",
        years: [
          { year: 2026, status: "planning_only" },
          { year: 2025, status: "filing" },
          { year: 2024, status: "filing" },
        ],
      },
    }),
    "GET /api/settings": () => ({ body: { language: "en" } }),
    "PUT /api/settings": (body) => ({ body }),
    "GET /api/returns": () => ({ body: rows }),
    "POST /api/returns": (body) => {
      const made = row({ id: "r_new", return_id: "default", ...(body as object) });
      rows = [made, ...rows];
      return { status: 201, body: made };
    },
    "GET /api/practice": () => ({ body: practice }),
  };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const route = `${init.method} ${path}`;
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ route, body, headers: init.headers as Record<string, string> });
    const reply = routes[route]?.(body) ?? error(404, "not_found");
    if (reply === "down") throw new TypeError("Failed to fetch");
    const { status = 200, body: out } = reply;
    return new Response(status === 204 ? null : JSON.stringify(out), { status });
  });
});

const go = (hash: string) => {
  window.location.hash = hash;
};
const open = async (hash = "") => {
  window.history.replaceState(null, "", `/${hash}`);
  render(<App opening={openSession()} />);
  await screen.findByRole("heading", { level: 1 });
};
const heading = (name: string | RegExp) => screen.findByRole("heading", { level: 1, name });

test("the token is exchanged once and leaves the address bar", async () => {
  await open("#t=abc_-123");
  await heading(en["home.title"]);
  expect(calls[0]).toMatchObject({ route: "POST /api/session", body: { token: "abc_-123" }, headers: { "X-TaxFill": "1" } });
  expect(calls.filter((c) => c.route === "POST /api/session")).toHaveLength(1);
  expect(window.location.href).not.toContain("abc_-123");
});

test("the session key goes with every request, and outlives a reload of this tab only", async () => {
  await open("#t=abc");
  await heading(en["home.title"]);
  const later = calls.filter((c) => c.route !== "POST /api/session");
  expect(later.length).toBeGreaterThan(2);
  for (const call of later) expect(call.headers["X-TaxFill-Key"], call.route).toBe("session-key");
  expect(window.sessionStorage.getItem("taxfill_key")).toBe("session-key");
  expect(document.cookie).not.toContain("session-key");
});

test("a used token is fine while the cookie still works", async () => {
  routes["POST /api/session"] = () => error(401, "token_invalid");
  await open("#t=used");
  await heading(en["home.title"]);
});

test("no session, a stopped server and a failed start each have their own screen", async () => {
  vi.stubGlobal("navigator", { ...window.navigator, language: "zh-CN", languages: ["zh-CN"] });
  routes["GET /api/app"] = () => error(401, "session_required");
  await open();
  await heading(zh["start.no_session.title"]);
  expect(document.documentElement.lang).toBe("zh-CN");
  // The saved choice cannot be read here, so the language can be picked; nothing is sent.
  const sent = calls.length;
  await userEvent.click(screen.getByRole("button", { name: "English" }));
  await heading(en["start.no_session.title"]);
  expect(calls).toHaveLength(sent);
  expect(screen.getByText(en["start.no_session.step2"])).toHaveTextContent("same command");
});

test("a server that stops while the page is open is noticed, and trying again recovers", async () => {
  await open();
  const running = routes;
  routes = Object.fromEntries(Object.keys(running).map((route) => [route, () => "down"]));
  act(() => go("#/returns"));
  await heading(en["start.stopped.title"]);
  expect(document.querySelector("img")).toBeNull(); // no file can be loaded now, so the logo must be inline
  routes = running;
  await userEvent.click(screen.getByRole("button", { name: en["common.retry"] }));
  await heading(en["returns.title"]);
});

test("a request the browser could not send does not end the page while the server still answers", async () => {
  await open();
  routes["GET /api/returns"] = () => "down";
  act(() => go("#/returns"));
  await heading(en["returns.title"]);
  expect(await screen.findByRole("alert")).toHaveTextContent(en["returns.load_failed"]);
  expect(calls.at(-1)).toMatchObject({ route: "GET /api/settings" });
  expect(screen.queryByText(en["start.stopped.title"])).toBeNull();
  routes["GET /api/returns"] = () => ({ body: [] });
  await userEvent.click(screen.getByRole("button", { name: en["common.retry"] }));
  await screen.findByText(en["returns.empty.title"]);
});

test("a session lost while the page is open is noticed", async () => {
  await open();
  routes["GET /api/returns"] = () => error(401, "session_required");
  act(() => go("#/returns"));
  await heading(en["start.no_session.title"]);
});

test("the 2026 card creates an estimate-only return and opens it", async () => {
  await open();
  const card = await screen.findByRole("button", { name: "Start: 2026 return" });
  await waitFor(() => expect(card).toBeEnabled());
  await userEvent.click(card);
  const title = await heading("2026 return");
  expect(calls.find((c) => c.route === "POST /api/returns")?.body).toEqual({ year: 2026, kind: "new" });
  expect(screen.getByText(en["badge.estimate"])).toBeVisible();
  expect(screen.getByText(en["return.estimate"])).toBeVisible();
  await waitFor(() => expect(title).toHaveFocus());
});

test("each card, and the create dialog, says what is not built before anything is created", async () => {
  await open();
  expect(await screen.findAllByText(en["home.not_built"])).toHaveLength(3);
  await userEvent.click(screen.getByRole("button", { name: en["home.choose_year"] }));
  expect(within(screen.getByRole("dialog")).getByText(en["home.not_built"])).toBeVisible();
});

test("a card with a return already started goes back to it", async () => {
  rows = [row()];
  await open();
  const link = await screen.findByRole("link", { name: "Continue: 2025 checkup" });
  expect(link).toHaveAttribute("href", "#/returns/r_1");
});

test("the amendment card asks for a year and offers only years that were filed", async () => {
  await open();
  await userEvent.click(screen.getByRole("button", { name: en["home.choose_year"] }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("radio", { name: /Amend a filed return/ })).toBeChecked();
  expect(within(dialog).getByRole("radio", { name: /Amend a filed return/ })).toHaveFocus();
  expect(within(dialog).getAllByRole("option").map((o) => o.textContent)).toEqual(["2025", "2024"]);
  await userEvent.selectOptions(within(dialog).getByRole("combobox"), "2024");
  await userEvent.click(within(dialog).getByRole("button", { name: en["create.submit"] }));
  await heading("2024 amendment");
});

test("a refused create keeps the dialog and explains", async () => {
  routes["POST /api/returns"] = () => error(503, "workspace_busy");
  await open("#/returns");
  await userEvent.click(screen.getByRole("button", { name: en["returns.create"] }));
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: en["create.submit"] }));
  expect(await screen.findByRole("alert")).toHaveTextContent(en["error.busy"]);
});

test("delete says what goes, and nothing is sent until it is confirmed", async () => {
  rows = [row()];
  routes["DELETE /api/returns/r_1"] = () => {
    rows = [];
    return { status: 204 };
  };
  await open("#/returns");
  const trash = await screen.findByRole("button", { name: "Delete 2025 checkup" });
  await userEvent.click(trash);
  const dialog = screen.getByRole("dialog");
  expect(dialog).toHaveTextContent(en["delete.item.files"]);
  await userEvent.click(within(dialog).getByRole("button", { name: en["common.cancel"] }));
  expect(calls.some((c) => c.route.startsWith("DELETE"))).toBe(false);
  await userEvent.click(trash);
  await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: en["delete.confirm"] }));
  await screen.findByText(en["returns.empty.title"]);
  await screen.findByText("2025 checkup was deleted.");
});

test("a return already deleted elsewhere: the dialog says so, and closing it removes the row", async () => {
  rows = [row()];
  routes["DELETE /api/returns/r_1"] = () => {
    rows = [];
    return error(404, "not_found");
  };
  await open("#/returns");
  await userEvent.click(await screen.findByRole("button", { name: "Delete 2025 checkup" }));
  const dialog = screen.getByRole("dialog");
  await userEvent.click(within(dialog).getByRole("button", { name: en["delete.confirm"] }));
  await within(dialog).findByText(en["delete.gone"]);
  expect(within(dialog).queryByRole("button", { name: en["delete.confirm"] })).toBeNull();
  await userEvent.click(within(dialog).getByRole("button", { name: en["common.close"] }));
  await screen.findByText(en["returns.empty.title"]);
  expect(screen.queryByText("2025 checkup")).toBeNull();
});

test("the language switch shows an error when the choice cannot be saved", async () => {
  routes["PUT /api/settings"] = () => error(500, "storage_unavailable");
  await open();
  await userEvent.click(screen.getAllByRole("button", { name: "中文" })[0]!);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(en["lang.not_saved"]);
  expect(alert).toHaveTextContent(en["error.storage"]);
  await heading(en["home.title"]);
});

test("the facts of a return hold terms and values only", async () => {
  rows = [row({ year: 2026, kind: "new", return_id: "default" })];
  await open("#/returns/r_1");
  await heading("2026 return");
  expect(screen.getByText(en["badge.estimate"]).closest("dl")).toBeNull();
});

test("a language change is saved, shown at once, and undone when saving fails", async () => {
  await open("#/settings");
  await userEvent.click(screen.getByRole("radio", { name: "中文" }));
  await heading(zh["settings.title"]);
  expect(calls.at(-1)).toMatchObject({ route: "PUT /api/settings", body: { language: "zh" } });
  expect(document.documentElement.lang).toBe("zh-CN");
  routes["PUT /api/settings"] = () => error(500, "storage_unavailable");
  await userEvent.click(screen.getByRole("radio", { name: "English" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(zh["error.storage"]);
  await heading(zh["settings.title"]);
});

test("the practice run goes forward, back and to the start, always marked fictional", async () => {
  await open("#/practice/1");
  const marked = () => expect(screen.getByText(en["practice.banner"])).toBeVisible();
  for (const title of ["The document", "The comparison", "The result"]) {
    marked();
    await userEvent.click(screen.getByRole("link", { name: `Next: ${title}` }));
    await heading(title);
  }
  marked();
  await screen.findByText("Alex gets back");
  expect(screen.getByText("$385")).toBeVisible();
  expect(screen.getByText("$215")).toBeVisible();
  await userEvent.click(screen.getByRole("link", { name: en["practice.back"] }));
  await heading("The comparison");
  await userEvent.click(screen.getByRole("button", { name: en["practice.restart"] }));
  await heading("Meet Alex");
  expect(calls.filter((c) => !c.route.startsWith("GET"))).toEqual([]);
});

test("every practice line opens to its source", async () => {
  await open("#/practice/3");
  await userEvent.click(await screen.findByRole("button", { name: "Show all 18 lines" }));
  const lines = screen.getAllByRole("button", { expanded: false });
  expect(lines).toHaveLength(18);
  for (const line of lines) {
    await userEvent.click(line);
    const panel = document.getElementById(line.getAttribute("aria-controls")!)!;
    expect(panel).not.toHaveTextContent(en["p3.op.other"]);
    expect(panel).not.toHaveTextContent(/[{}]/);
    expect(within(panel).getAllByRole("link").length).toBeGreaterThan(0);
  }
  await userEvent.click(screen.getByRole("button", { name: /Line 15/ }));
  expect(screen.getByText("Recomputed: $68,000 − $15,750 = $52,250")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: /Line 37/ }));
  expect(screen.getByText("Recomputed: $6,415 − $6,800 = −$385, below zero, so enter $0")).toBeVisible();
});

test("every line that differs is shown from the start", async () => {
  await open("#/practice/3");
  await screen.findByText("6 of 18 lines differ. On the others, no mismatch found.");
  expect(screen.getAllByText(/^Differs by/)).toHaveLength(6);
  expect(screen.getByRole("button", { name: /Line 35a/ })).toBeVisible();
});

test("unknown server codes in the practice run fall back to plain text", async () => {
  const odd = structuredClone(practice);
  odd.lines[0]!.key = "future_key";
  odd.identity.result.status = "dual_status";
  odd.identity.result.reason_codes = ["future_reason"];
  routes["GET /api/practice"] = () => ({ body: odd });
  await open("#/practice/1");
  expect(await screen.findByText(en["p1.result.other"])).toBeVisible();
  expect(screen.getByText(en["p1.reason.other"])).toBeVisible();
  act(() => go("#/practice/3"));
  expect(await screen.findByText(en["line.other"])).toBeVisible();
});

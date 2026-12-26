import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { toDraft, toValue, type PresenceDraft, type VisaRow } from "../src/lib/answers";
import type { Question } from "../src/lib/api";
import { outcomeOf } from "../src/lib/conclusion";
import { HALF_TYPED, seams, today } from "../src/lib/days";
import { formatCount } from "../src/lib/format";
import { InterviewStore, keyOf } from "../src/lib/interview-store";
import { openStep, outcomeNow, stepsNow } from "../src/lib/interview";
import { printMoney, readMoney } from "../src/lib/money";
import { backPath, documentsPath, filedPath, identityPath, linesPath, parseRoute, questionsPath, withBack } from "../src/lib/router";
import { readable } from "../src/lib/text";
import { PATHS, pathsFor } from "../src/lib/visas";
import { translate, type MessageKey } from "../src/i18n";
import { describeAnswer } from "../src/lib/describe";
import backend from "./backend.fixture.json";
import { FakeReturn, studentReturn } from "./fake-return";

test("amounts are read as people type them, and never guessed", () => {
  for (const typed of ["68,000.00", "$68,000", "$ 68 000", "68000", " ６８，０００．００ ", "068000.0"])
    expect(readMoney(typed), typed).toBe("68000.00");
  expect(readMoney("")).toBe("");
  expect(readMoney("-12.5")).toBe("-12.50");
  expect(readMoney("0")).toBe("0.00");
  for (const typed of ["6800,00", "68.000,00", "68,00", "1.234", "12abc", "1,2345", "--5", "1e5", "(5)", "$"])
    expect(readMoney(typed), typed).toBeUndefined();
  expect(printMoney("1234567.80")).toBe("1,234,567.80");
});

test("gaps, overlaps and an open period in the middle are found between neighbours", () => {
  expect(seams([{ start: "2022-01-01", end: "2022-06-30" }, { start: "2022-07-01", end: null }])).toEqual([]);
  expect(seams([{ start: "2022-01-01", end: "2022-06-29" }, { start: "2022-07-01", end: null }])).toMatchObject([
    { kind: "gap", from: "2022-06-30", to: "2022-06-30", before: 0, after: 1 },
  ]);
  expect(seams([{ start: "2022-01-01", end: "2022-07-02" }, { start: "2022-07-01", end: null }])).toMatchObject([{ kind: "overlap" }]);
  expect(seams([{ start: "2022-01-01", end: null }, { start: "2022-07-01", end: null }])).toMatchObject([{ kind: "open" }]);
});

const question = (control: Question["control"], value: unknown = null): Question =>
  ({ id: "x", person: "taxpayer", step: "status", control, state: value === null ? "open" : "answered", value, needed: true });

test("a saved answer survives the way into the control and back", () => {
  const values: [Question["control"], unknown][] = [
    ["yes_no", false],
    ["integer", 2024],
    ["visa_periods", [{ status: "F-1", activity: null, start: "2022-08-15", end: null }]],
    ["presence", { trips: [{ left: "2025-01-02", returned: null }], no_trips: false, day_counts: { 2024: 0 } }],
    ["presence", { trips: [], no_trips: true, day_counts: {} }],
    ["dependents", []],
    ["dependents", [{ name: "Robin", relationship: null, born: null, has_ssn: false, us_status: null }]],
    ["filed_forms", { 2024: "1040" }],
    ["state_periods", { no_us_home: false, no_us_work: true, worked: [], lived: [{ state: "CA", start: "2025-01-01", end: null }] }],
  ];
  for (const [control, value] of values) {
    const q = question(control, value);
    expect(toValue(q, toDraft(q)), control).toEqual(value);
  }
});

test("half an answer is not one", () => {
  const visa = (row: Partial<VisaRow>) =>
    toValue(question("visa_periods"), [{ status: "F-1", activity: "", start: "2022-01-01", end: "2023-01-01", ongoing: false, ...row }]);
  expect(visa({})).toHaveLength(1);
  for (const row of [{ status: "" }, { start: "" }, { end: "" }, { end: "2021-01-01" }, { status: "J-1" }]) expect(visa(row)).toBeUndefined();
  // The browser calls a date field empty while a part of the date stands in it. That is no answer taken back.
  const child = (born: string) => ({ any: true, rows: [{ name: "Robin", relationship: "", born, has_ssn: "", us_status: "" }] });
  for (const [control, half, none] of [["date", HALF_TYPED, ""], ["dependents", child(HALF_TYPED), child("")]] as const) {
    expect(toValue(question(control), half), control).toBeUndefined();
    expect(toValue(question(control), none), control).not.toBeUndefined();
  }
  const presence = (draft: Partial<PresenceDraft>) => toValue(question("presence"), { left: null, trips: [], counts: {}, ...draft });
  expect(presence({})).toBeNull();
  expect(presence({ left: true })).toBeUndefined();
  expect(presence({ counts: { 2025: "about 300" } })).toBeUndefined();
  expect(presence({ counts: { 2025: "３００" } })).toEqual({ trips: [], no_trips: false, day_counts: { 2025: 300 } });
});

test("the one-click visa paths leave every date to the person", () => {
  for (const [name, path] of Object.entries(PATHS))
    for (const row of path()) expect([row.start, row.end], name).toEqual(["", ""]);
});

test("a spouse is offered the visas of a family, and first", () => {
  expect(pathsFor("spouse").slice(0, 3)).toEqual(["h4", "f2", "j2"]);
  expect(pathsFor("taxpayer")).toEqual(pathsFor("spouse").slice(3));
  // Still on it, unless the person says otherwise.
  for (const id of ["h4", "f2", "j2"] as const) expect(PATHS[id]().map((row) => row.ongoing)).toEqual([true]);
});

test("an answer that is not definitive is never shown as one", () => {
  const base = new FakeReturn().interview().conclusion;
  const like = (over: object) => outcomeOf({ ...base, ...over });
  const nonresident = { status: "nonresident", return_form: "1040-NR", definitive: true, supported: true };
  expect(like(nonresident)).toBe("nonresident");
  expect(like({ ...nonresident, definitive: false })).toBe("undetermined");
  expect(like({ ...nonresident, return_form: "1040" })).toBe("undetermined");
  expect(like({ ...nonresident, supported: false })).toBe("unsupported");
  expect(like({ status: "dual_status", return_form: "dual_status", definitive: true })).toBe("dual_status");
  expect(like({ status: "future", return_form: "9999", definitive: true })).toBe("undetermined");
  const continues = { status: "undetermined", return_form: "undetermined", definitive: false, reason_codes: ["section_6013_election_continues", "x"] };
  expect(like(continues)).toBe("choice_continues");
});

test("addresses inside a return go there and back", () => {
  for (const [path, route] of [
    [identityPath("r_1"), { page: "interview", id: "r_1" }],
    [identityPath("r_1", "status", "spouse.us_status"), { page: "interview", id: "r_1", step: "status", question: "spouse.us_status" }],
    [documentsPath("r_1", "new", "K-1 (1041)"), { page: "papers", id: "r_1", doc: "new", kind: "K-1 (1041)" }],
    [documentsPath("r_1", "d_9"), { page: "papers", id: "r_1", doc: "d_9" }],
  ] as const)
    expect(parseRoute(`#${path}`)).toMatchObject(route);
  // The page that sent the person there for one thing, and the lines that are asked for.
  const lines = [{ form: "f1040", line: "13a" }, { form: "f1040", line: "7b.childs_capital_gain_amount" }];
  for (const [path, route] of [
    [questionsPath("r_1", "taxpayer.treaty_exemption"), { page: "questions", id: "r_1", question: "taxpayer.treaty_exemption" }],
    [linesPath("r_1", lines), { page: "filed", id: "r_1", part: "lines", lines, back: undefined }],
    // A form alone is all of that schedule.
    [linesPath("r_1", [{ form: "sched_8812", line: "" }]), { page: "filed", part: "lines", lines: [{ form: "sched_8812", line: "" }] }],
    [withBack(linesPath("r_1", lines), "draft"), { page: "filed", part: "lines", lines, back: "draft" }],
    [withBack(filedPath("r_1", "history"), "results"), { page: "filed", part: "history", lines: undefined, back: "results" }],
    [withBack(documentsPath("r_1", "new", "W-2"), "results"), { page: "papers", doc: "new", kind: "W-2", back: "results" }],
    [withBack(identityPath("r_1", "status", "taxpayer.us_status"), "questions"), { page: "interview", step: "status", question: "taxpayer.us_status", back: "questions" }],
    [withBack(identityPath("r_1"), undefined), { page: "interview", back: undefined }],
    [backPath("r_1", "questions"), { page: "questions", id: "r_1" }],
    [backPath("r_1", "results"), { page: "checkup", id: "r_1" }],
    [backPath("r_1", "draft"), { page: "amend", id: "r_1" }],
    // What nobody of us wrote leads nowhere else.
    ["/returns/r_1/filed/lines?lines=../x,.,f1040.,&back=https://example.com", { page: "filed", part: "lines", lines: undefined, back: undefined }],
  ] as const)
    expect(parseRoute(`#${path}`), path).toMatchObject(route);
  expect(parseRoute("#/returns/r_1/elsewhere")).toEqual({ page: "missing" });
  expect(parseRoute("#/returns/%E0%A4%A/identity")).toEqual({ page: "missing" });
});

test("positions, amounts, rates and days are written for a reader", () => {
  expect(readable({ trip: 0, other: 1, period: 2, year: 2025, expected: "4216.00", rate: "0.062", through: "2025-12-01" }, "en")).toEqual({
    trip: 1, other: 2, period: 3, year: 2025, expected: "$4,216", rate: "6.2%", through: "Dec 1, 2025",
  });
  expect(readable({ rate: "0.0145" }, "en").rate).toBe("1.45%");
  expect(readable({ rate: "30" }, "en").rate).toBe("30%");
  expect(formatCount("2.00")).toBe("2");
  expect(formatCount("-1.00", { sign: true })).toBe("−1");
  vi.useFakeTimers({ now: new Date(2026, 3, 9, 23, 30) });
  expect(today()).toBe("2026-04-09");
  vi.useRealTimers();
});

// ── saving ─────────────────────────────────────────────────────────────────
let fake: FakeReturn;
let down: boolean;
let sent: unknown[];
beforeEach(() => {
  fake = new FakeReturn();
  down = false;
  sent = [];
  vi.useFakeTimers();
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const body = init.body ? JSON.parse(init.body as string) : undefined;
    if (init.method !== "GET") sent.push(body);
    const reply = down
      ? { status: 503, body: { error: { code: "workspace_busy", params: {} } } }
      : fake.handle(init.method!, path.replace("/api/returns/r_1", ""), body)!;
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  });
});
afterEach(() => vi.useRealTimers());
const settle = () => vi.advanceTimersByTimeAsync(1000);
async function opened() {
  const store = new InterviewStore("r_1");
  await store.load();
  const find = (key: string) => store.get().sheet!.questions.find((q) => keyOf(q) === key)!;
  return { store, find };
}

test("typing is saved once, after a pause; a pick at once", async () => {
  const { store, find } = await opened();
  for (const name of ["A", "Al", "Alex"]) store.edit(find("taxpayer.name"), name);
  expect(sent).toHaveLength(0);
  await settle();
  expect(sent).toMatchObject([{ question: "name", state: "answered", value: "Alex" }]);
  store.edit(find("taxpayer.us_status"), "neither", true);
  await vi.advanceTimersByTimeAsync(0);
  expect(sent).toHaveLength(2);
  await settle();
  expect(store.get()).toMatchObject({ saving: false, saved: true, entries: {} });
  expect(openStep(store.get().sheet!)).toBe("status");
});

test("a pause in the middle of typing leaves the field as it is; leaving it shows what is saved", async () => {
  const { store, find } = await opened();
  const name = () => find("taxpayer.name");
  store.edit(name(), "Mei ");
  await settle();
  expect(sent).toMatchObject([{ value: "Mei" }]);
  expect(store.draftOf(name())).toBe("Mei ");
  // It is saved all the same: nothing to warn of, and the page may say so.
  expect([store.isEditing(name()), store.unsaved(), store.stuck()]).toEqual([false, [], []]);
  store.edit(name(), "Mei Fictional");
  await settle();
  expect(name().value).toBe("Mei Fictional");
  // Typed and deleted again: what is in the field is what the server has.
  store.edit(name(), "Mei Fictional ");
  await settle();
  expect(sent).toHaveLength(2);
  expect(store.draftOf(name())).toBe("Mei Fictional ");
  store.leave();
  expect(store.draftOf(name())).toBe("Mei Fictional");
  expect(store.get().entries).toEqual({});
});

test("what is typed while the last answer is on its way is saved after it, and stays", async () => {
  const { store, find } = await opened();
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    await new Promise((done) => setTimeout(done, 2000));
    return answer(path, init);
  });
  store.edit(find("taxpayer.name"), "Mei ");
  await vi.advanceTimersByTimeAsync(800);
  store.edit(find("taxpayer.name"), "Mei F");
  await vi.advanceTimersByTimeAsync(1500);
  expect(store.draftOf(find("taxpayer.name"))).toBe("Mei F");
  expect(store.get().entries["taxpayer.name"]?.conflict).toBeUndefined();
  await vi.advanceTimersByTimeAsync(4000);
  expect(find("taxpayer.name").value).toBe("Mei F");
  expect(store.unsaved()).toEqual([]);
});

test("an emptied field takes the answer back only once the person has left it", async () => {
  const { store, find } = await opened();
  const name = () => find("taxpayer.name");
  store.edit(name(), "Mei");
  await settle();
  store.edit(name(), "");
  await settle();
  expect(sent).toHaveLength(1);
  expect(name()).toMatchObject({ state: "answered", value: "Mei" });
  // Not saved, and it says so.
  expect([store.unsaved(), store.stuck().map(keyOf), store.isUnfinished(name())]).toEqual([["taxpayer.name"], ["taxpayer.name"], true]);
  for (const typed of ["M", "Ming"]) store.edit(name(), typed);
  await settle();
  expect(sent.slice(1)).toMatchObject([{ state: "answered", value: "Ming" }]);
  // Left empty, on purpose, for another field or for another page.
  store.edit(name(), "");
  store.edit(find("taxpayer.birth_date"), "1998-05-04");
  await settle();
  expect(sent.slice(2)).toMatchObject([{ question: "name", state: "clear" }, { question: "birth_date", value: "1998-05-04" }]);
  expect(name().state).toBe("open");
});

test("another answer changed elsewhere: this one is sent again by itself", async () => {
  const { store, find } = await opened();
  fake.write("taxpayer.marital_status", "married");
  store.edit(find("taxpayer.us_status"), "citizen", true);
  await settle();
  expect(sent).toHaveLength(2);
  expect(find("taxpayer.us_status").value).toBe("citizen");
  expect(find("taxpayer.marital_status").value).toBe("married");
});

test("the same answer changed elsewhere: what is typed stays until the person decides", async () => {
  const { store, find } = await opened();
  fake.write("taxpayer.name", "Theirs");
  store.edit(find("taxpayer.name"), "Mine");
  await settle();
  expect(store.get().entries["taxpayer.name"]?.conflict).toBe(true);
  expect(store.draftOf(find("taxpayer.name"))).toBe("Mine");
  expect(find("taxpayer.name").value).toBe("Theirs");
  store.settle(find("taxpayer.name"), "mine");
  await settle();
  expect(find("taxpayer.name").value).toBe("Mine");
  expect(store.unsaved()).toEqual([]);
});

test("a busy workspace keeps the answer, and trying again saves it", async () => {
  const { store, find } = await opened();
  down = true;
  store.edit(find("taxpayer.name"), "Alex");
  await settle();
  expect(store.get().saveError).toMatchObject({ code: "workspace_busy" });
  expect(store.draftOf(find("taxpayer.name"))).toBe("Alex");
  down = false;
  store.retry();
  await settle();
  expect(find("taxpayer.name").value).toBe("Alex");
  expect(store.get().saveError).toBeUndefined();
});

/** The next read is answered with what the server has now, and comes when the test says so. */
function lateRead() {
  const answer = globalThis.fetch;
  let come = () => {};
  const until = new Promise<void>((resolve) => (come = resolve));
  let first = true;
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const mine = first && init.method === "GET";
    if (mine) first = false;
    const reply = await answer(path, init);
    if (mine) await until;
    return reply;
  });
  return () => come();
}

test("a read that comes late does not put the old answers back", async () => {
  const { store, find } = await opened();
  const come = lateRead();
  const loaded = store.load();
  await settle();
  store.edit(find("taxpayer.us_status"), "neither", true);
  await settle();
  come();
  await loaded;
  await settle();
  expect(find("taxpayer.us_status")).toMatchObject({ state: "answered", value: "neither" });
  expect(sent).toHaveLength(1); // sent once, with the revision that the read brought
  expect(store.get()).toMatchObject({ saving: false, pending: false, saved: true, entries: {} });
});

test("a read that brings another answer to the same question leaves it to the person", async () => {
  const { store, find } = await opened();
  fake.write("taxpayer.us_status", "neither");
  const come = lateRead();
  const loaded = store.load();
  store.edit(find("taxpayer.us_status"), "citizen", true);
  come();
  await loaded;
  await settle();
  expect(store.get().entries["taxpayer.us_status"]?.conflict).toBe(true);
  expect(sent).toEqual([]);
  store.settle(find("taxpayer.us_status"), "mine");
  await settle();
  expect(find("taxpayer.us_status").value).toBe("citizen");
});

test("a refused answer stays in the control with its reason", async () => {
  const { store, find } = await opened();
  fake.write("taxpayer.us_status", "neither");
  fake.write("taxpayer.first_entry", "2022-08-15");
  await store.load();
  store.edit(find("taxpayer.presence"), { left: true, trips: [{ left: "2020-01-01", returned: "2020-01-09", away: false }], counts: {} });
  await settle();
  expect(store.get().entries["taxpayer.presence"]?.problem).toMatchObject({ code: "trip_before_first_entry", params: { trip: 0 } });
  expect(store.isEditing(find("taxpayer.presence"))).toBe(true);
});

test("where someone worked keeps what another program recorded about working remotely", () => {
  const place = { state: "CA", start: "2025-01-01", end: "2025-12-31" };
  const rows = [
    { ...place, remote: null, employer_state: "NY" },
    { ...place, remote: null, employer_state: null },
    { ...place, remote: false, employer_state: "NY" },
    { ...place, remote: true, employer_state: "NY" },
  ];
  const q = question("state_periods", { lived: [], worked: rows, no_us_home: true, no_us_work: false });
  expect(toValue(q, toDraft(q))).toMatchObject({ worked: rows });
});

test("an edit that is not saved keeps the conclusion open, and its step", async () => {
  fake = studentReturn();
  for (const { id, person } of backend.questions)
    if (!fake.answers.has(`${person}.${id}`)) fake.answers.set(`${person}.${id}`, { state: "unknown", value: null });
  const { store, find } = await opened();
  const { sheet: interview } = store.get();
  expect(outcomeNow(interview!, store.stuck())).toBe("nonresident");
  store.edit(find("taxpayer.presence"), { left: true, trips: [{ left: "", returned: "", away: false }], counts: {} });
  expect(outcomeNow(interview!, store.stuck())).toBe("undetermined");
  expect(openStep(interview!, store.stuck())).toBe("presence");
  expect(stepsNow(interview!, store.stuck()).find((s) => s.id === "presence")!.state).toBe("started");
  // A finished answer on its way to the server is not in doubt; one that a failed save kept back is.
  down = true;
  store.edit(find("taxpayer.first_entry"), "2022-08-16");
  store.edit(find("taxpayer.presence"), { left: false, trips: [], counts: {} });
  expect(store.stuck()).toEqual([]);
  await settle();
  expect(outcomeNow(interview!, store.stuck())).toBe("undetermined");
  // One the conclusion does not read leaves it alone, but its step is open all the same.
  down = false;
  store.retry();
  await settle();
  store.edit(find("taxpayer.dependents"), { any: true, rows: [] });
  expect(outcomeNow(store.get().sheet!, store.stuck())).toBe("nonresident");
  expect(stepsNow(store.get().sheet!, store.stuck()).find((s) => s.id === "household")!.state).not.toBe("done");
});

test("a saved answer is told in one line", () => {
  const t = (key: MessageKey, params = {}) => translate("en", key, params);
  const say = (control: Question["control"], value: unknown, id = "x") => describeAnswer(t, { ...question(control, value), id }, 2025, "en");
  expect(say("text", "Ming B. Li")).toBe("Ming B. Li");
  expect(say("text", null)).toBe("not answered");
  expect(say("choice", "neither", "us_status")).toBe("Neither");
  expect(say("visa_periods", [{ status: "F-1", activity: null, start: "2022-08-15", end: null }])).toBe("F-1 (student): since Aug 15, 2022");
  expect(say("presence", { trips: [{ left: "2025-01-02", returned: "2025-01-09" }], no_trips: false, day_counts: { 2024: 300 } })).toBe(
    "Trip 1: Jan 2, 2025 to Jan 9, 2025; 2024: 300 days",
  );
  expect(say("filed_forms", { 2024: "1040-NR" }, "filed_forms")).toBe("2024: Form 1040-NR (nonresident)");
  for (const { id, person, control } of backend.questions)
    expect(describeAnswer(t, { ...question(control as Question["control"]), id, person: person as "taxpayer" }, 2025, "en")).toBe("not answered");
});

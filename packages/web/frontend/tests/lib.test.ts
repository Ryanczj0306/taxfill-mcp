import { expect, test } from "vitest";
import { translate } from "../src/i18n";
import { ApiError } from "../src/lib/api";
import { formatDate, formatMoney, isZero, safeUrl, subtract } from "../src/lib/format";
import { parseRoute, returnPath } from "../src/lib/router";
import { errorText, returnTitle, stageText, stateOption } from "../src/lib/text";
import { applyTheme, readTheme, saveTheme } from "../src/lib/theme";
import type { MessageKey, Params } from "../src/i18n";

const t = (key: MessageKey, params?: Params) => translate("en", key, params);

test("money is re-punctuated, never rounded", () => {
  expect(formatMoney("6800.00")).toBe("$6,800");
  expect(formatMoney("1234567.05")).toBe("$1,234,567.05");
  expect(formatMoney("90071992547409931.10")).toBe("$90,071,992,547,409,931.10");
  expect(formatMoney("-215.00")).toBe("\u2212$215");
  expect(formatMoney("600.00", { sign: true })).toBe("+$600");
  expect(formatMoney("-0.00")).toBe("$0");
  expect(formatMoney("n/a")).toBe("n/a");
  expect(isZero("0.00")).toBe(true);
  expect(isZero("0.01")).toBe(false);
});

test("a difference is exact, with its sign", () => {
  expect(subtract("6415.00", "6800.00")).toBe("-385.00");
  expect(subtract("68000.00", "15750")).toBe("52250.00");
  expect(subtract("0.10", "0.05")).toBe("0.05");
  expect(subtract("-1.5", "0")).toBe("-1.50");
  expect(subtract("90071992547409931.10", "0.01")).toBe("90071992547409931.09");
  expect(subtract("5.00", "5.00")).toBe("0.00");
  expect(subtract("n/a", "1")).toBeUndefined();
});

test("typing the two letters of a state finds it in both languages", () => {
  expect(stateOption(t, "TX")).toBe("TX Texas");
  expect(stateOption((key, params) => translate("zh", key, params), "TX")).toBe("TX 得克萨斯（德州）");
});

test("a calendar date does not move a day", () => {
  expect(formatDate("2026-12-21", "en")).toBe("Dec 21, 2026");
  expect(formatDate("2026-12-21", "zh-CN")).toBe("2026年12月21日");
  expect(formatDate("garbage", "en")).toBe("garbage");
});

test("only https addresses become links", () => {
  expect(safeUrl("https://www.irs.gov/x")).toBeDefined();
  expect(safeUrl("javascript:alert(1)")).toBeUndefined();
  expect(safeUrl("nope")).toBeUndefined();
});

test("routes", () => {
  expect(parseRoute("")).toEqual({ page: "home" });
  expect(parseRoute("#/")).toEqual({ page: "home" });
  expect(parseRoute("#/practice")).toEqual({ page: "practice", step: 1 });
  expect(parseRoute("#/practice/4")).toEqual({ page: "practice", step: 4 });
  for (const bad of ["#/practice/5", "#/practice/x", "#/nope", "#/settings/x", "#/returns/%", "#/returns/a/b"])
    expect(parseRoute(bad), bad).toEqual({ page: "missing" });
  expect(parseRoute(`#${returnPath("a/b c")}`)).toEqual({ page: "return", id: "a/b c" });
});

test("returns of one kind and year can be told apart", () => {
  const title = (kind: "new" | "checkup", return_id: string) => returnTitle(t, { kind, year: 2025, return_id });
  expect(title("new", "default")).toBe("2025 return");
  expect(title("new", "new-1")).toBe("2025 return (2)");
  expect(title("checkup", "checkup-1")).toBe("2025 checkup");
  expect(title("checkup", "checkup-2")).toBe("2025 checkup (2)");
  expect(title("new", "spouse")).toBe("2025 return (spouse)");
});

test("server codes map to text, and an unknown code is safe", () => {
  expect(errorText(t, new ApiError("workspace_busy", 503)).text).toBe(t("error.busy"));
  expect(errorText(t, new ApiError("brand_new", 500))).toEqual({ text: t("error.unknown"), code: "brand_new" });
  expect(errorText(t, new ApiError("/Users/x <b>", 500)).code).toBeUndefined();
  expect(errorText(t, new ApiError("constructor", 500)).text).toBe(t("error.unknown"));
  expect(stageText(t, "en", { stage: "drafts", exported: null, outdated: false })).toBe("Has drafts");
  expect(stageText(t, "en", { stage: "something", exported: null, outdated: false })).toBe("Saved");
  expect(stageText(t, "en", { stage: "exported", exported: "2026-03-02T10:00:00+00:00", outdated: false })).toBe("Exported on Mar 2, 2026");
  expect(stageText(t, "en", { stage: "exported", exported: "2026-03-02T10:00:00+00:00", outdated: true })).toBe("Changed since the PDF of Mar 2, 2026");
});

test("the theme is kept in a cookie, because the port changes at every launch", () => {
  expect(readTheme()).toBe("system");
  saveTheme("dark");
  expect(readTheme()).toBe("dark");
  expect(document.documentElement.dataset.theme).toBe("dark");
  saveTheme("system");
  expect(readTheme()).toBe("system");
  expect(document.documentElement.dataset.theme).toBeUndefined();
  applyTheme("light");
  expect(document.documentElement.dataset.theme).toBe("light");
});

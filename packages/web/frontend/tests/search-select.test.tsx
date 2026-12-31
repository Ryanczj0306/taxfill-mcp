import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import { CountrySelect, LIKELY } from "../src/components/country-select";
import { LanguageProvider } from "../src/i18n";
import type { Language } from "../src/lib/api";
import { countries } from "../src/lib/places";
import { find } from "../src/lib/search";

const first = (locale: string, typed: string) => find(countries(locale), typed, LIKELY)[0]?.code;

test("a country is found by its Chinese and English name, its code, its pinyin and other names people use", () => {
  for (const locale of ["zh-CN", "en"]) {
    for (const typed of ["中国", "中", "中國", "中国大陆", "china", "China ", "CN", "zhongguo"]) expect(first(locale, typed), `${locale} ${typed}`).toBe("CN");
    for (const [typed, code] of [["韩国", "KR"], ["korea", "KR"], ["印度", "IN"], ["india", "IN"], ["台湾", "TW"], ["香港", "HK"], ["英国", "GB"], ["uk", "GB"],
      ["cote d'ivoire", "CI"], ["turkey", "TR"], ["USA", "US"]] as const) expect(first(locale, typed), `${locale} ${typed}`).toBe(code);
  }
  expect(find(countries("zh-CN"), "没有这个国家")).toEqual([]);
});

function Page({ language, said }: { language: Language; said: (code: string) => void }) {
  const [value, setValue] = useState("");
  return (
    <LanguageProvider language={language}>
      <label htmlFor="c">国家</label>
      <CountrySelect id="c" value={value} onValue={(code) => (setValue(code), said(code))} />
      <button type="button">next</button>
    </LanguageProvider>
  );
}
const show = (language: Language = "zh") => {
  const said = vi.fn();
  render(<Page language={language} said={said} />);
  return { said, field: screen.getByRole("combobox", { name: "国家" }) };
};

test("China stands at the top and in the whole list", async () => {
  const { said, field } = show();
  await userEvent.click(field);
  const [often, all] = screen.getAllByRole("group");
  expect(within(often!).getAllByRole("option")[0]).toHaveTextContent("中国");
  expect(within(all!).getByRole("option", { name: "中国" })).toBeInTheDocument();
  expect((await axe.run(document.body, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } })).violations.map((v) => v.id)).toEqual([]);
  await userEvent.click(within(all!).getByRole("option", { name: "中国" }));
  expect(said.mock.calls).toEqual([["CN"]]);
  expect(field).toHaveValue("中国");
  expect(screen.queryByRole("listbox")).toBeNull();
});

test("an input method's half-written letters neither empty the list nor choose anything", () => {
  const { said, field } = show();
  fireEvent.click(field);
  const all = screen.getAllByRole("option").length;
  fireEvent.compositionStart(field);
  fireEvent.change(field, { target: { value: "zhong guo x" } });
  expect(screen.getAllByRole("option")).toHaveLength(all);
  fireEvent.keyDown(field, { key: "Enter", keyCode: 229 });
  expect(said).not.toHaveBeenCalled();
  fireEvent.change(field, { target: { value: "中国" } });
  fireEvent.compositionEnd(field);
  expect(screen.getAllByRole("option")[0]).toHaveTextContent("中国");
  fireEvent.keyDown(field, { key: "Enter" });
  expect(said.mock.calls).toEqual([["CN"]]);
});

test("only an entry of the list becomes the answer", async () => {
  const { said, field } = show();
  await userEvent.type(field, "没有这个");
  expect(screen.getByRole("status")).toHaveTextContent("没有找到");
  await userEvent.tab();
  expect(field).toHaveValue("");
  expect(said).not.toHaveBeenCalled();
  await userEvent.type(field, "巴西");
  await userEvent.tab(); // written out in full, and left without Enter
  expect(said).toHaveBeenLastCalledWith("BR");
  await userEvent.click(field);
  await userEvent.keyboard("{Escape}");
  expect(field).toHaveValue("巴西");
  await userEvent.clear(field);
  await userEvent.tab();
  expect(said).toHaveBeenLastCalledWith("");
});

test("the arrow keys go through the list", async () => {
  const { said, field } = show("en");
  field.focus();
  await userEvent.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{Enter}");
  expect(said.mock.calls).toEqual([["IN"]]);
});

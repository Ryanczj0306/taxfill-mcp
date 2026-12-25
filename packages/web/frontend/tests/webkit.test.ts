import { afterEach, beforeAll, expect, test, vi } from "vitest";
import { helpWebKit } from "../src/lib/webkit";

// jsdom never focuses what is clicked, which is what WebKit does with a button.
beforeAll(helpWebKit);
afterEach(() => void (document.body.innerHTML = ""));
const press = (selector: string) => document.querySelector(selector)!.dispatchEvent(new MouseEvent("click", { bubbles: true }));

test("a button that is clicked has the focus before anything else hears of the click", () => {
  document.body.innerHTML = `<main><button id="open"><svg></svg><span>Open</span></button><a href="#x">Go</a><input /></main>`;
  let had: Element | null = null;
  document.querySelector("main")!.addEventListener("click", () => (had = document.activeElement), true);
  press("span");
  expect(had).toBe(document.querySelector("button"));
  // What is no button is left alone.
  document.querySelector("input")!.focus();
  press("a");
  expect(document.activeElement).toBe(document.querySelector("input"));
});

test("a field that gets the focus is brought into view, but not while the mouse is down on it", () => {
  const shown = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
  document.body.innerHTML = `<h1 tabindex="-1">Title</h1><input />`;
  const input = document.querySelector("input")!;
  // jsdom knows neither ":focus-visible" for a field nor ":active".
  const matches = vi.spyOn(input, "matches").mockReturnValue(true);
  input.focus();
  expect(matches).toHaveBeenCalledWith(":focus-visible:not(:active, [tabindex='-1'])");
  expect(shown.mock.contexts).toEqual([input]);
  document.querySelector("h1")!.focus();
  expect(shown).toHaveBeenCalledTimes(1);
});

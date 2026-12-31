import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { flushSync } from "react-dom";
import { afterEach, beforeAll, expect, test } from "vitest";
import { keepInput } from "../src/lib/keep-input";

beforeAll(keepInput);
let redraw = () => {};
let undo = () => {};
afterEach(() => undo());

/** Draws the page again after the first listener of the event, as a browser does with an answer that has just come. */
function drawnBetween(type: string) {
  const root = document.body.firstElementChild!;
  const listener = () => flushSync(redraw);
  root.addEventListener(type, listener, true);
  undo = () => root.removeEventListener(type, listener, true);
}
function Page() {
  const [turn, setTurn] = useState(0);
  const [text, setText] = useState("");
  const [state, setState] = useState("CA");
  const [ticked, setTicked] = useState(false);
  redraw = () => setTurn((n) => n + 1);
  return (
    <>
      <input aria-label="amount" value={text} data-turn={turn} onChange={(e) => setText(e.target.value)} />
      <select aria-label="state" value={state} data-turn={turn} onChange={(e) => setState(e.target.value)}>
        <option>CA</option>
        <option>NY</option>
      </select>
      <input type="checkbox" aria-label="tick" checked={ticked} data-turn={turn} onChange={(e) => setTicked(e.target.checked)} />
      <output>{JSON.stringify([text, state, ticked])}</output>
    </>
  );
}
const said = () => screen.getByRole("status").textContent;

test("an amount typed while the page is drawn again is not lost", () => {
  render(<Page />);
  drawnBetween("input");
  fireEvent.input(screen.getByLabelText("amount"), { target: { value: "6,800.00" } });
  expect(screen.getByLabelText("amount")).toHaveValue("6,800.00");
  expect(said()).toBe('["6,800.00","CA",false]');
});

test("nor is a state that is picked, nor a tick", () => {
  render(<Page />);
  drawnBetween("change");
  fireEvent.change(screen.getByLabelText("state"), { target: { value: "NY" } });
  expect(said()).toBe('["","NY",false]');
  undo();
  drawnBetween("click");
  fireEvent.click(screen.getByLabelText("tick"));
  expect(said()).toBe('["","NY",true]');
  fireEvent.click(screen.getByLabelText("tick"));
  expect(said()).toBe('["","NY",false]');
});

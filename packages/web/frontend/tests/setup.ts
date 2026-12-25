import "@testing-library/jest-dom/vitest";

import { cleanup, configure } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { forgetInterviews } from "../src/lib/interview-store";
import { forgetDrafts } from "../src/lib/drafts";
import { forgetReturnQuestions } from "../src/lib/return-questions";

// What is typed is sent after a pause of 700 ms. The usual limit of one second is too close to that on a busy machine.
configure({ asyncUtilTimeout: process.env.CI ? 15_000 : 3000 });

// jsdom has <dialog> but not its modal methods.
HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
  this.open = true;
};
HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
  this.open = false;
  this.dispatchEvent(new Event("close"));
};
window.scrollTo = () => {};
Element.prototype.scrollIntoView ??= () => {};

afterEach(() => {
  cleanup();
  forgetInterviews();
  forgetDrafts();
  forgetReturnQuestions();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
  document.cookie = "taxfill_theme=; Max-Age=0; Path=/";
  delete document.documentElement.dataset.theme;
  window.history.replaceState(null, "", "/");
});

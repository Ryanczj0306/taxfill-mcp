import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";
import { forgetInterviews } from "../src/lib/interview-store";
import { forgetDocumentDrafts } from "../src/lib/document-drafts";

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
  forgetDocumentDrafts();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
  document.cookie = "taxfill_theme=; Max-Age=0; Path=/";
  delete document.documentElement.dataset.theme;
  window.history.replaceState(null, "", "/");
});

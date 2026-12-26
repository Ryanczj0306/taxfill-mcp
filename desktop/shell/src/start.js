// Runs in every page before its own scripts. The page can tell this program something only through an address that is
// caught and never loaded (address.rs).
window.__TAXFILL_SHELL__ = true;
window.print = () => {
  location.href = "taxfill-shell:print";
};
// On an empty place the menu of the right button has only "Reload", and that one would not ask about unsaved input.
addEventListener("contextmenu", (event) => {
  if (!String(getSelection()) && !event.target.closest?.("a, input, textarea, img, canvas")) event.preventDefault();
});

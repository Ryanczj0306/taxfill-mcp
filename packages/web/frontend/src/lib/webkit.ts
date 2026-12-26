/** What WebKit (Safari, and the web view of a Mac app) leaves out, and the other browsers do. */
export function helpWebKit(): void {
  // It does not focus a button that is clicked. A dialog or a menu then has nothing to give the focus back to, and a card
  // whose buttons change does not know where the person was. In the capture phase: before anything else hears of the click.
  document.addEventListener(
    "click",
    ({ target }) => {
      const button = target instanceof Element ? target.closest("button") : null;
      if (button && button !== document.activeElement) button.focus({ preventScroll: true });
    },
    true,
  );
  // It takes no notice of scroll-margin when the focus moves, and a field then stays under the bar with the Save button.
  // Not while the mouse is down on it: the click would end up on something else.
  document.addEventListener("focusin", ({ target }) => {
    if (target instanceof Element && target.matches(":focus-visible:not(:active, [tabindex='-1'])")) target.scrollIntoView({ block: "nearest" });
  });
  // When the page gets shorter at its end, it moves the page up only with the next picture. Until then a press is counted from
  // the old position and hits nothing: a button does not go where it says. Measuring the page moves it at once.
  new MutationObserver(() => void document.documentElement.scrollHeight).observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
  });
}

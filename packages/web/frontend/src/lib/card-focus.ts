import { useEffect, type MouseEvent } from "react";

/** The button pressed last in a question's card. Its own press can remove it or switch it off, often only once the server
 *  has answered. */
let pressed: { card: string; button: HTMLButtonElement } | undefined;
const isGone = ({ isConnected, disabled }: HTMLButtonElement) => !isConnected || disabled;

/**
 * Keeps the focus in a card whose buttons come and go, also where the answer moves the card to another list: the browser
 * alone would let it fall to the top of the page. Spread the result on the card's element.
 */
export function useCardFocus(card: string) {
  useEffect(() => {
    if (pressed?.card !== card || !isGone(pressed.button)) return;
    const { button } = pressed;
    pressed = undefined;
    // An editor may know a better place, and says so right after the press.
    setTimeout(() => {
      const [element, at] = [document.getElementById(card), document.activeElement];
      if (!element || (at && at !== document.body && at !== button)) return;
      const { top, bottom } = element.getBoundingClientRect();
      element.focus({ preventScroll: bottom > 0 && top < window.innerHeight });
    });
  });
  return {
    id: card,
    tabIndex: -1,
    onClickCapture: ({ target }: MouseEvent) => {
      const button = (target as Element).closest("button");
      if (button) pressed = { card, button };
    },
  };
}

import { useEffect, useLayoutEffect, useRef, type FocusEvent, type MouseEvent } from "react";

/** The button pressed last in a question's card. Its own press can remove it or switch it off, often only once the server
 *  has answered. */
let pressed: { card: string; button: HTMLButtonElement } | undefined;
const isGone = ({ isConnected, disabled }: HTMLButtonElement) => !isConnected || disabled;
/** The card that is moved to another list right now, with the focus in it: React takes it away and draws it anew. */
let moved: string | undefined;

function show(card: HTMLElement) {
  const { top, bottom } = card.getBoundingClientRect();
  card.focus({ preventScroll: bottom > 0 && top < window.innerHeight });
}

/** Whether the focus went somewhere else on this page. Another window in front takes it only for a while: whoever looks
 *  at the paper there goes on typing here. */
export const isLeft = ({ target }: FocusEvent) => target !== document.activeElement;

/**
 * Keeps the focus in a card whose buttons come and go, also where the answer moves the card to another list: the browser
 * alone would let it fall to the top of the page. `onLeave`: the person is out of a field of the card. Spread the result on
 * the card's element.
 */
export function useCardFocus(card: string, onLeave: () => void) {
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const element = ref.current!;
    if (moved === card) show(element);
    return () => {
      if (!element.contains(document.activeElement)) return;
      moved = card;
      queueMicrotask(() => (moved = undefined)); // the new one is drawn before that, or it was not a move
    };
  }, [card]);
  useEffect(() => {
    if (pressed?.card !== card || !isGone(pressed.button)) return;
    const { button } = pressed;
    pressed = undefined;
    // An editor may know a better place, and says so right after the press.
    setTimeout(() => {
      const [element, at] = [document.getElementById(card), document.activeElement];
      if (element && (!at || at === document.body || at === button)) show(element);
    });
  });
  return {
    ref,
    id: card,
    tabIndex: -1,
    onBlur: (event: FocusEvent) => {
      if (isLeft(event)) onLeave();
    },
    onClickCapture: ({ target }: MouseEvent) => {
      const button = (target as Element).closest("button");
      if (button) pressed = { card, button };
    },
  };
}

type Control = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
const isControl = (target: EventTarget | null): target is Control =>
  target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement;
const ticks = (control: Control): control is HTMLInputElement => control instanceof HTMLInputElement && (control.type === "checkbox" || control.type === "radio");

/**
 * Keeps what was just typed or picked when the page is drawn again at that very moment.
 *
 * React hears of an input twice, on the way down to the field and on the way up, and takes the new value only the second
 * time. A browser lets waiting work run in between. If an answer of the server draws the page there, React puts the old
 * value back into the field, then finds nothing changed, and an amount is gone without a word. So the value is noted before
 * React hears of it and, if it is gone at the field itself, put back before the second time. Seen in WebKit: 19 of
 * 1,250 forms that a test filled in while the page was still loading had lost an amount, and none of 1,247 with this.
 */
export function keepInput(): void {
  for (const type of ["input", "change", "click"])
    window.addEventListener(
      type,
      ({ target }) => {
        // A box or a button is changed by the click, all else by "input" or "change".
        if (!isControl(target) || ticks(target) !== (type === "click")) return;
        const name = ticks(target) ? "checked" : "value";
        const now = (target as HTMLInputElement)[name];
        const caret = target instanceof HTMLSelectElement || ticks(target) ? null : target.selectionStart;
        target.addEventListener(
          type,
          () => {
            if ((target as HTMLInputElement)[name] === now) return;
            // Past React's own note of the value, which stands on the field itself: it must see a change.
            Object.getOwnPropertyDescriptor(Object.getPrototypeOf(target), name)!.set!.call(target, now);
            if (caret !== null) (target as HTMLInputElement).setSelectionRange(caret, caret);
          },
          { once: true },
        );
      },
      true,
    );
}

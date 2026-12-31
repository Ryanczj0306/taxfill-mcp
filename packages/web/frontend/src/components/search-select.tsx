import { ChevronDown } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type ComponentProps, type KeyboardEvent } from "react";
import { Input } from "@/components/fields";
import { useI18n } from "@/i18n";
import { isLeft } from "@/lib/card-focus";
import { find, plain, type Choice } from "@/lib/search";
import { cn } from "@/lib/utils";

/**
 * A long list to choose from by typing. The browser's own list cannot be searched in Chinese. Only an entry of the list
 * becomes the value: other text goes back to what was chosen before, and an emptied field takes the choice away.
 */
export function SearchSelect({ value, onValue, options, common, onBlur, className, disabled, ...props }: {
  value: string;
  onValue: (code: string) => void;
  options: Choice[];
  /** Codes that also stand at the top, under a heading of their own, until something is typed. */
  common?: { label: string; rest: string; codes: string[] };
} & Pick<ComponentProps<"input">, "id" | "aria-describedby" | "aria-invalid" | "aria-label" | "onBlur" | "className" | "disabled">) {
  const { t } = useI18n();
  const made = useId();
  const list = `${props.id ?? made}-list`;
  const [open, setOpen] = useState(false);
  /** What is typed; undefined while the field shows the choice. */
  const [typed, setTyped] = useState<string>();
  /** What the list is searched for: an input method's half-written letters are not looked up. */
  const [sought, setSought] = useState("");
  const [at, setAt] = useState(-1);
  const composing = useRef(false);
  const area = useRef<HTMLUListElement>(null);
  const chosen = options.find(({ code }) => code === value);
  const groups = useMemo(() => {
    if (plain(sought) !== "") return [{ label: undefined, items: find(options, sought, common?.codes) }];
    const top = (common?.codes ?? []).flatMap((code) => options.filter((o) => o.code === code));
    // The top ones stand in the whole list too: whoever scrolls to "Z" for 中国 finds it there.
    return common && top.length > 0 ? [{ label: common.label, items: top }, { label: common.rest, items: options }] : [{ label: undefined, items: options }];
  }, [options, common, sought]);
  const shown = groups.flatMap(({ items }) => items);
  const optionId = (i: number) => `${list}-${i}`;

  useEffect(() => {
    if (open && at >= 0) area.current?.querySelector(`[data-at="${at}"]`)?.scrollIntoView?.({ block: "nearest" });
  }, [open, at]);

  // Under a field at the bottom of the window the list would open out of sight.
  useEffect(() => {
    if (open) area.current?.scrollIntoView?.({ block: "nearest" });
  }, [open]);

  const show = () => {
    if (open) return;
    setOpen(true);
    setAt(shown.findIndex(({ code }) => code === value));
  };
  const close = () => {
    setOpen(false);
    setTyped(undefined);
    setSought("");
    setAt(-1);
  };
  const choose = (code: string) => {
    close();
    if (code !== value) onValue(code);
  };
  const look = (text: string) => {
    setSought(text);
    setAt(plain(text) === "" ? -1 : 0);
  };
  const press = (event: KeyboardEvent<HTMLInputElement>) => {
    // 229: the key belongs to the input method. Safari sends Enter so, after the characters are in.
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) return show();
      const step = event.key === "ArrowDown" ? 1 : -1;
      if (shown.length > 0) setAt(at < 0 ? (step > 0 ? 0 : shown.length - 1) : (at + step + shown.length) % shown.length);
    } else if (event.key === "Enter" && open) {
      event.preventDefault();
      if (shown[at]) choose(shown[at].code);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      event.stopPropagation();
      close();
    }
  };
  let n = -1;
  return (
    <span className={cn("relative block", className)}>
      <Input
        {...props}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={open ? list : undefined}
        aria-activedescendant={open && shown[at] ? optionId(at) : undefined}
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        disabled={disabled}
        maxLength={60}
        className="pr-10"
        placeholder={t("search.placeholder")}
        value={typed ?? chosen?.name ?? ""}
        onClick={(event) => {
          if (typed === undefined) event.currentTarget.select();
          show();
        }}
        onKeyDown={press}
        onCompositionStart={() => (composing.current = true)}
        onCompositionEnd={(event) => {
          composing.current = false;
          look(event.currentTarget.value);
        }}
        onChange={(event) => {
          setTyped(event.target.value);
          setOpen(true);
          if (!composing.current) look(event.target.value);
        }}
        onBlur={(event) => {
          if (!isLeft(event)) return;
          if (typed !== undefined) {
            const same = options.find(({ name, code }) => [name, code].some((word) => plain(word) === plain(typed)));
            if (same) choose(same.code);
            else if (plain(typed) === "") choose("");
          }
          close();
          onBlur?.(event);
        }}
      />
      <ChevronDown aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-3 my-auto size-4 text-muted" />
      {open && shown.length > 0 && (
        <ul
          ref={area}
          id={list}
          role="listbox"
          aria-label={t("search.list")}
          // The focus stays in the field, also while the list is scrolled.
          onMouseDown={(event) => event.preventDefault()}
          className="absolute inset-x-0 top-full z-30 mt-1 max-h-72 overflow-y-auto rounded-lg border border-field bg-surface py-1 shadow-lg"
        >
          {groups.map(({ label, items }, g) => (
            <li key={label ?? g} role="presentation">
              <ul role="group" aria-label={label ?? t("search.list")}>
                {label && (
                  <li role="presentation" className="px-3 pb-1 pt-2 text-fine text-muted">
                    {label}
                  </li>
                )}
                {items.map(({ code, name }) => {
                  const i = ++n;
                  return (
                    <li
                      key={code}
                      id={optionId(i)}
                      data-at={i}
                      data-code={code}
                      role="option"
                      aria-selected={code === value}
                      onMouseMove={() => i !== at && setAt(i)}
                      onClick={() => choose(code)}
                      className={cn("flex min-h-11 cursor-pointer items-center px-3", i === at && "bg-accent-soft", code === value && "font-semibold")}
                    >
                      {name}
                    </li>
                  );
                })}
              </ul>
            </li>
          ))}
        </ul>
      )}
      <span role="status" className="mt-1.5 block text-small text-muted empty:hidden">
        {open && shown.length === 0 && t("search.none", { typed: sought.trim() })}
      </span>
    </span>
  );
}

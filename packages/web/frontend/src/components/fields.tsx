import { ChevronDown } from "lucide-react";
import { useId, type ComponentProps, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";

const control =
  "min-h-12 w-full min-w-0 rounded-lg border border-field bg-surface px-3 text-body text-ink aria-invalid:border-danger";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(control, className)} {...props} />;
}

export function MoneyInput({
  value,
  onValue,
  count = false,
  className,
  ...props
}: {
  value: string;
  onValue: (value: string) => void;
  /** The line holds a number of children or steps: no dollar sign and no cents. */
  count?: boolean;
} & Omit<ComponentProps<"input">, "value">) {
  const { t } = useI18n();
  return (
    <span className="relative block">
      {!count && (
        <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 left-3 flex items-center text-muted">
          {t("money.sign")}
        </span>
      )}
      <Input
        inputMode={count ? "numeric" : "decimal"}
        autoComplete="off"
        placeholder={t("doc.not_entered")}
        value={count ? value.replace(/\.00$/, "") : value}
        maxLength={30}
        onChange={(event) => onValue(event.target.value)}
        {...props}
        className={cn("pl-7 text-right text-lead tabular-nums placeholder:text-small placeholder:text-muted", className)}
      />
    </span>
  );
}

export function Select({ className, ...props }: ComponentProps<"select">) {
  return <select className={cn(control, className)} {...props} />;
}

export function Problem({ id, children }: { id?: string; children: ReactNode }) {
  return children ? (
    <p id={id} className="mt-1.5 text-small text-danger">
      {children}
    </p>
  ) : null;
}

/** A labelled control with its hint and its problem tied to it. `children` gets the ids. */
export function Field({
  id: given,
  label,
  hint,
  problem,
  className,
  children,
}: {
  /** For a link that leads to the control. */
  id?: string;
  label: ReactNode;
  hint?: ReactNode;
  problem?: ReactNode;
  className?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: true }) => ReactNode;
}) {
  const made = useId();
  const id = given ?? made;
  const described = [hint && `${id}-hint`, problem && `${id}-problem`].filter(Boolean).join(" ");
  return (
    <div className={cn("min-w-0", className)}>
      <label htmlFor={id} className="mb-1 block text-small font-medium">
        {label}
      </label>
      {children({ id, "aria-describedby": described || undefined, "aria-invalid": problem ? true : undefined })}
      {hint && (
        <p id={`${id}-hint`} className="mt-1 text-fine text-muted">
          {hint}
        </p>
      )}
      <Problem id={`${id}-problem`}>{problem}</Problem>
    </div>
  );
}

export function DateField({
  value,
  onChange,
  min,
  max,
  ...field
}: Omit<ComponentProps<typeof Field>, "children"> & {
  value: string;
  onChange: (value: string) => void;
  /** What the browser's calendar offers. A typed date can still lie outside. */
  min?: string;
  max?: string;
}) {
  return (
    <Field {...field}>
      {(ids) => <Input type="date" value={value} min={min} max={max} onChange={(event) => onChange(event.target.value)} {...ids} />}
    </Field>
  );
}

export function Checkbox({ label, className, ...props }: ComponentProps<"input"> & { label: ReactNode }) {
  return (
    // The padding tells two labels apart that take two lines each. One line is lower than min-h-11 with it.
    <label className={cn("flex min-h-11 items-center gap-2.5 py-1.5 text-small", className)}>
      <input type="checkbox" className="size-5 shrink-0 accent-accent" {...props} />
      <span>{label}</span>
    </label>
  );
}

/** Radio buttons as rows wide enough for a thumb. */
export function Choices({
  value,
  options,
  onPick,
  labelledBy,
  inline = false,
}: {
  value: string | null;
  options: { value: string; text: string; hint?: string }[];
  onPick: (value: string) => void;
  labelledBy?: string;
  inline?: boolean;
}) {
  const name = useId();
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className={cn("gap-2", inline ? "flex flex-wrap" : "grid")}>
      {options.map((option) => (
        <label
          key={option.value}
          className={cn(
            "flex min-h-12 items-start gap-3 rounded-xl border border-line px-4 py-2.5 has-checked:border-accent has-checked:bg-accent-soft hover:border-field",
            inline && "min-w-28",
          )}
        >
          <input
            type="radio"
            name={name}
            checked={value === option.value}
            onChange={() => onPick(option.value)}
            className="mt-1 size-4 shrink-0 accent-accent"
          />
          <span>
            <span className="block">{option.text}</span>
            {option.hint && <span className="block text-fine text-muted">{option.hint}</span>}
          </span>
        </label>
      ))}
    </div>
  );
}

/** A small button inside the page's text: a suggestion to take, never something already done. */
export function Suggestion({ children, ...props }: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className="mt-1.5 inline-flex min-h-9 items-center rounded-lg border border-accent px-3 py-1 text-left text-fine font-medium text-accent hover:bg-accent-soft"
      {...props}
    >
      {children}
    </button>
  );
}

export function More({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="group text-small">
      <summary className="inline-flex min-h-11 list-none items-center gap-1.5 text-accent underline-offset-4 hover:underline [&::-webkit-details-marker]:hidden">
        <ChevronDown aria-hidden="true" className="size-4 transition-transform group-open:rotate-180" />
        {summary}
      </summary>
      <div className="max-w-[38rem] space-y-2 pb-2 text-muted">{children}</div>
    </details>
  );
}

/** One row of an editable list. */
export function RowCard({ title, onRemove, children }: { title: string; onRemove: () => void; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div role="group" aria-label={title} className="rounded-xl border border-line bg-bg p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="text-small font-semibold">{title}</p>
        <Button variant="danger-ghost" className="-my-2 -mr-2 px-3" aria-label={t("row.remove_label", { title })} onClick={onRemove}>
          {t("row.remove")}
        </Button>
      </div>
      {children}
    </div>
  );
}

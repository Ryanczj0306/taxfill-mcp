import { CircleAlert } from "lucide-react";
import { useRef, useState, type ComponentProps, type FormEvent } from "react";
import { ErrorNote, useAfterDraw } from "@/components/common";
import { Checkbox, Choices, CountrySelect, DateInput, Field, Input, MoneyInput, More, Problem, Select } from "@/components/fields";
import { SaveBar } from "@/components/save-bar";
import { keyOr, useI18n } from "@/i18n";
import { printedName } from "@/i18n/zh/printed";
import { ApiError, type BoxSpec, type DocumentInput, type DocumentKind, type Note, type Owner, type TaxDocument } from "@/lib/api";
import { percentAYear, readDay } from "@/lib/days";
import type { FormDraft } from "@/lib/document-drafts";
import { formatCount, formatMoney } from "@/lib/format";
import { printMoney, readMoney } from "@/lib/money";
import { boxNumber, isAbroad, isCodeAmount, isDayBox, layout, payerBox, splitCodeAmount, splitLabel } from "@/lib/paper";
import { COUNTRIES, countryName, IN_THE_US } from "@/lib/places";
import { noteText, sentences } from "@/lib/text";
import { cn } from "@/lib/utils";

export function draftFrom(kind: DocumentKind, document?: TaxDocument, married = false): FormDraft {
  const types = new Map(kind.boxes.map((box) => [box.key, box.type]));
  const boxes = Object.fromEntries(
    Object.entries(document?.boxes ?? {}).map(([key, value]) => [
      key,
      typeof value !== "string"
        ? value
        : types.get(key) === "money"
          ? printMoney(value)
          : isCodeAmount(kind.kind, key)
            ? printCode(value)
            : isDayBox(kind.kind, key)
              ? readDay(value) || value
              : value,
    ]),
  );
  const named = payerBox(kind.boxes);
  const payer = document?.payer || (named && typeof boxes[named] === "string" ? boxes[named] : "");
  return { owner: document?.owner ?? (married ? "" : "taxpayer"), payer, boxes };
}

function printCode(text: string): string {
  const { code, amount } = splitCodeAmount(text);
  return `${code} ${printMoney(readMoney(amount) || amount)}`.trim();
}

const boxId = (key: string) => `box-${key}`;

type Bad = "money" | "code_amount" | "day" | "owner";
/** What the server takes, or the boxes that cannot be read as they are typed. */
function read(kind: DocumentKind, draft: FormDraft): { input: DocumentInput; bad: Record<string, Bad> } {
  const boxes: DocumentInput["boxes"] = {};
  const bad: Record<string, Bad> = {};
  for (const { key, type } of kind.boxes) {
    const value = draft.boxes[key];
    if (typeof value === "boolean") {
      if (value) boxes[key] = true;
      continue;
    }
    if (value === undefined || value.trim() === "") continue;
    if (type === "money") {
      const amount = readMoney(value);
      if (amount === undefined) bad[key] = "money";
      else boxes[key] = amount;
    } else if (isCodeAmount(kind.kind, key)) {
      const { code, amount } = splitCodeAmount(value);
      const read = readMoney(amount);
      if (code === "" || read === undefined) bad[key] = "code_amount";
      else boxes[key] = read === "" ? code.toUpperCase() : `${code.toUpperCase()} ${read}`;
    } else if (isDayBox(kind.kind, key)) {
      if (readDay(value)) boxes[key] = readDay(value);
      else bad[key] = "day";
    } else boxes[key] = value.trim();
  }
  const payer = draft.payer.trim();
  const named = payerBox(kind.boxes);
  if (named && payer) boxes[named] = payer;
  return { input: { owner: draft.owner || "taxpayer", payer, boxes }, bad };
}

/** Where two drafts would save as different documents: "owner", "payer" or a box's key. What cannot be read counts as a
 *  difference. */
export function differences(kind: DocumentKind, a: FormDraft, b: FormDraft): string[] {
  const [one, two] = [a, b].map((draft) => {
    const { input, bad } = read(kind, draft);
    return (key: string) =>
      JSON.stringify(
        key === "owner" ? draft.owner : key === "payer" ? input.payer : key in bad ? [bad[key], draft.boxes[key]] : (input.boxes[key] ?? null),
      );
  });
  const payer = payerBox(kind.boxes);
  const keys = ["owner", "payer", ...kind.boxes.map((box) => box.key).filter((key) => key !== payer)];
  return keys.filter((key) => one!(key) !== two!(key));
}
export const isChanged = (kind: DocumentKind, a: FormDraft, b: FormDraft) => differences(kind, a, b).length > 0;

/** What the other version of a document has where it differs from the form. */
export function OtherVersion({ kind, draft, other }: { kind: DocumentKind; draft: FormDraft; other: FormDraft }) {
  const { t, language, locale } = useI18n();
  const rows = differences(kind, draft, other).map((key) => {
    const box = kind.boxes.find((b) => b.key === key);
    const value = key === "owner" ? other.owner && t(`doc.owner.${other.owner}`) : key === "payer" ? other.payer : other.boxes[key];
    return {
      key,
      name: box ? `${boxPlace(t, box)} ${boxName(box, language).main}`.trim() : t(key === "owner" ? "doc.owner" : payerLabel(kind.kind)),
      value: typeof value === "boolean" || box?.type === "checkbox" ? t(value ? "yes" : "no") : (box?.key === "country" && value ? countryName(locale, value) : value) || t("doc.not_entered"),
    };
  });
  if (rows.length === 0) return null;
  return (
    <div className="mt-2">
      <p>{t("doc.conflict.other")}</p>
      <ul className="list-disc pl-5">
        {rows.map(({ key, name, value }) => (
          <li key={key} className="break-words">
            {t("answer.pair", { name, value })}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** One paper form. It is saved with a button, unlike the questions: a half-copied form is not a document. */
export function DocumentForm({
  kind,
  document,
  married,
  year,
  draft,
  onDraft,
  unsaved,
  onSave,
  ...bar
}: {
  kind: DocumentKind;
  document?: TaxDocument;
  married: boolean;
  year?: number;
  draft: FormDraft;
  onDraft: (draft: FormDraft) => void;
  /** Something here differs from what is saved. */
  unsaved: boolean;
  onSave: (input: DocumentInput) => Promise<void>;
} & Pick<ComponentProps<typeof SaveBar>, "onDiscard" | "saved" | "turn" | "children">) {
  const { t, locale, language } = useI18n();
  const after = useAfterDraw();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [tried, setTried] = useState(false);
  const [touched, setTouched] = useState<Record<string, true>>({});
  const summary = useRef<HTMLDivElement>(null);
  const { input, bad } = read(kind, draft);
  const refused = problemsOf(error);
  // Nobody else can own it once the person is not married, whatever a draft from before leaves open.
  const owners = kind.owners.length > 1 && (married || (document !== undefined && document.owner !== "taxpayer"));
  if (owners && draft.owner === "") bad.owner = "owner";

  // Checks speak about what was saved: they go once the form no longer shows that.
  const clean = document !== undefined && !isChanged(kind, draft, draftFrom(kind, document));
  const checks = clean ? document.checks : [];

  const boxProblem = (box: BoxSpec): string | undefined => {
    const wrong = bad[box.key];
    // What was saved as no day shows as an empty field.
    if (wrong && wrong !== "owner" && (tried || touched[box.key] || (clean && wrong === "day"))) return t(`doc.bad_${wrong}`);
    const server = refused.find((p) => p.params.box === box.key);
    return server && noteText(t, server, locale);
  };
  const setBox = (key: string, value: string | boolean) => {
    if (refused.some((p) => p.params.box === key)) setError(undefined);
    onDraft({ ...draft, boxes: { ...draft.boxes, [key]: value } });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setTried(true);
    if (Object.keys(bad).length > 0) return after(() => summary.current?.focus());
    setBusy(true);
    setError(undefined);
    try {
      await onSave(input);
      setTried(false);
    } catch (caught) {
      setError(caught);
      after(() => summary.current?.focus());
    } finally {
      setBusy(false);
    }
  };

  const name = (box: BoxSpec) => boxName(box, language);
  const listed = [
    ...(tried ? Object.keys(bad) : []).map((key) => ({ key, text: key === "owner" ? t("doc.owner") : undefined })),
    ...refused.flatMap((p) => (typeof p.params.box === "string" ? [{ key: p.params.box, text: undefined }] : [])),
  ];
  const general = error !== undefined && refused.length === 0;
  const elsewhere = refused.filter((p) => typeof p.params.box !== "string" && p.params.field !== "payer");
  const payerProblem = refused.find((p) => p.code === "payer_invalid" || p.params.field === "payer");

  return (
    <form onSubmit={submit} noValidate className="space-y-6">
      <div ref={summary} tabIndex={-1} className="outline-none empty:hidden">
        {general && <ErrorNote error={error} title={t("doc.save_failed")} />}
        {(listed.length > 0 || elsewhere.length > 0 || payerProblem) && (
          <div role="alert" className="rounded-xl border border-danger bg-surface p-4">
            <p className="font-semibold">{t("doc.fix.title")}</p>
            {elsewhere.map((p) => (
              <p key={p.code} className="text-small">
                {noteText(t, p, locale)}
              </p>
            ))}
            <ul className="mt-1 list-disc pl-5">
              {listed.map(({ key, text }) => {
                const box = kind.boxes.find((b) => b.key === key);
                return (
                  <li key={key}>
                    <button
                      type="button"
                      className="min-h-9 text-left text-small text-accent underline underline-offset-4"
                      onClick={() => window.document.getElementById(boxId(key))?.focus()}
                    >
                      {text ?? (box ? `${boxPlace(t, box)} ${name(box).main}` : key)}
                    </button>
                  </li>
                );
              })}
              {payerProblem && <li className="text-small">{t(payerLabel(kind.kind))}</li>}
            </ul>
          </div>
        )}
      </div>

      {owners && (
        <div id={boxId("owner")} tabIndex={-1} className="outline-none">
          <p id="doc-owner" className="mb-2 font-medium">
            {t("doc.owner")}
          </p>
          <Choices
            inline
            labelledBy="doc-owner"
            value={draft.owner || null}
            onPick={(owner) => onDraft({ ...draft, owner: owner as Owner })}
            options={kind.owners.map((owner) => ({ value: owner, text: t(`doc.owner.${owner}`) }))}
          />
          <Problem>{tried && bad.owner && t("doc.owner_missing")}</Problem>
        </div>
      )}

      <div className="overflow-hidden rounded-xl border-2 border-field bg-surface">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-b-2 border-field px-4 py-3">
          {/* A paper without a number goes by its name. */}
          <p className="text-heading font-semibold" lang={/\d/.test(kind.kind) ? "en" : undefined}>
            {/\d/.test(kind.kind) ? kind.kind : t(keyOr(`kindname.${kind.kind}`, "kindname.other"))}
          </p>
          <p className="text-small text-muted" lang="en">
            {kind.title}
          </p>
        </div>
        <div className="border-b border-field p-4">
          <Field
            label={t(payerLabel(kind.kind))}
            hint={t(keyOr(`doc.payer_hint.${kind.kind}`, "doc.payer_hint"))}
            problem={payerProblem && noteText(t, payerProblem, locale)}
          >
            {(ids) => (
              <Input
                value={draft.payer}
                maxLength={200}
                autoComplete="off"
                onChange={(event) => onDraft({ ...draft, payer: event.target.value })}
                {...ids}
              />
            )}
          </Field>
        </div>
        {layout(kind.kind, kind.boxes).map((row) => (
          <div
            key={row[0]!.key}
            className={cn(
              "grid divide-y divide-field border-b border-field last:border-b-0 sm:divide-x sm:divide-y-0",
              row.length === 2 && "sm:grid-cols-2",
              row.length === 3 && "sm:grid-cols-3",
            )}
          >
            {row.map((box) => (
              <Box
                key={box.key}
                kind={kind.kind}
                currencies={kind.currencies}
                rate={kind.rates?.[String(year)]?.[String(draft.boxes.currency ?? "")]}
                currency={String(draft.boxes.currency ?? "")}
                aYear={box.key === "interest_at_end" ? rateOfDeposit(draft.boxes) : undefined}
                box={box}
                value={draft.boxes[box.key]}
                onChange={(value) => setBox(box.key, value)}
                onBlur={() => setTouched((before) => ({ ...before, [box.key]: true }))}
                problem={boxProblem(box)}
                checks={checks.filter((check) => (check.boxes[0] ?? "") === box.key && !(box.key in bad))}
                missing={clean && document.missing.includes(box.key)}
              />
            ))}
          </div>
        ))}
      </div>
      {checks
        .filter((check) => !kind.boxes.some((box) => box.key === check.boxes[0]))
        .map((check) => (
          <CheckNote key={check.code} check={check} />
        ))}

      {kind.more_boxes && <p className="text-small">{t("doc.more_boxes")}</p>}
      <p className="text-small text-muted">{t("doc.empty_rule")}</p>
      <More summary={t("doc.no_ssn")}>
        <p>{t("doc.no_ssn.body")}</p>
      </More>

      <SaveBar busy={busy} unsaved={unsaved} save={t("doc.save")} {...bar} />
    </form>
  );
}

/** Everything wrong with what was sent: every reason is in `problems`, and the error itself is the first. */
export function problemsOf(error: unknown): Note[] {
  if (!(error instanceof ApiError) || error.status !== 422) return [];
  const { problems, ...params } = error.params;
  const all: Note[] = Array.isArray(problems) ? (problems as Note[]) : [{ code: error.code, params }];
  return all[0]?.code === "invalid_request" ? [] : all.map((p) => ({ code: p.code, params: p.params ?? {} }));
}

const currencyName = (language: string, code: string) => new Intl.DisplayNames([language], { type: "currency" }).of(code) ?? code;

type T = ReturnType<typeof useI18n>["t"];
export const payerLabel = (kind: string) => keyOr(`doc.payer.${kind}`, "doc.payer");

function boxPlace(t: T, box: BoxSpec): string {
  const { place } = splitLabel(box.label);
  const number = boxNumber(place);
  return number ? t("doc.box", { box: number }) : (place ?? "");
}
/** The box's name in the page's language; `printed` is what the paper says, when that is something else. */
function boxName(box: BoxSpec, language: string): { main: string; printed?: string } {
  const printed = splitLabel(box.label).name;
  const chinese = language === "zh" ? printedName(printed) : undefined;
  return chinese ? { main: chinese, printed } : { main: printed };
}

/** `day`: on a date field the one thing that can be odd is the year. */
function CheckNote({ check, day = false }: { check: TaxDocument["checks"][number]; day?: boolean }) {
  const { t, locale } = useI18n();
  return (
    <p className="mt-2 flex gap-2 rounded-lg bg-accent-soft px-3 py-2 text-small">
      <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-accent" />
      <span>{day ? t("doc.other_year") : noteText(t, check, locale, "check")}</span>
    </p>
  );
}

function Box({
  kind,
  currencies = [],
  rate,
  currency = "",
  aYear,
  box,
  value,
  onChange,
  onBlur,
  problem,
  checks,
  missing,
}: {
  kind: string;
  currencies?: string[];
  /** Of an entry about a bank abroad: the two rates of its currency in the year, and the currency. */
  rate?: [string, string];
  currency?: string;
  /** What the deposit pays by what is typed, in percent a year. */
  aYear?: string;
  box: BoxSpec;
  value: string | boolean | undefined;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
  problem?: string;
  checks: TaxDocument["checks"];
  missing: boolean;
}) {
  const { t, language } = useI18n();
  const id = boxId(box.key);
  const { main, printed } = boxName(box, language);
  const { place } = splitLabel(box.label);
  const number = boxNumber(place);
  const hint = keyOr(`box.${kind}.${box.key}.hint`, "doc.box");
  const named = language === "en" || printed !== undefined;
  const described =
    [
      hint !== "doc.box" && `${id}-hint`,
      problem && `${id}-problem`,
      (checks.length > 0 || missing) && `${id}-checks`,
    ]
      .filter(Boolean)
      .join(" ") || undefined;
  const words = (
    <>
      {place && (
        <span className="mr-1.5 font-semibold tabular-nums">
          {number ? (
            <>
              <span className="sr-only">{t("doc.box", { box: number })}</span>
              <span aria-hidden="true">{number}</span>
            </>
          ) : (
            <span lang="en">{place}</span>
          )}
        </span>
      )}{" "}
      <span lang={named ? undefined : "en"}>{main}</span>{" "}
      {printed && (
        <span lang="en" className="block text-fine font-normal text-muted">
          {printed}
        </span>
      )}
    </>
  );
  const notes = (
    <>
      {hint !== "doc.box" && (
        <p id={`${id}-hint`} className="mt-1.5 whitespace-pre-line text-fine text-muted">
          {sentences([t(hint), ...(rate && currency !== "USD" && box.key === "balance_december_31"
            ? [t("doc.limit_in_currency", { currency, single: inCurrency(50_000, rate[1]), joint: inCurrency(100_000, rate[1]) })] : [])])}
        </p>
      )}
      <Problem id={`${id}-problem`}>{problem}</Problem>
      {(checks.length > 0 || missing) && (
        <div id={`${id}-checks`}>
          {missing && (
            <p className="mt-2 flex gap-2 rounded-lg bg-accent-soft px-3 py-2 text-small">
              <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-accent" />
              {t("doc.box_missing")}
            </p>
          )}
          {checks.map((check) => (
            <CheckNote key={check.code} check={check} day={isDayBox(kind, box.key)} />
          ))}
        </div>
      )}
    </>
  );
  if (box.type === "checkbox")
    return (
      <div className="min-w-0 px-4 py-2">
        <Checkbox
          id={id}
          label={words}
          checked={value === true}
          onChange={(event) => onChange(event.target.checked)}
          aria-describedby={described}
        />
        {notes}
      </div>
    );
  const text = typeof value === "string" ? value : "";
  const dollars = rate && currency !== "USD" && box.type === "money" ? inDollars(text, rate[OF_THE_YEAR.has(box.key) ? 0 : 1]) : undefined;
  const shared = { id, "aria-describedby": [described, dollars && `${id}-dollars`, aYear && `${id}-year`].filter(Boolean).join(" ") || undefined, "aria-invalid": problem ? (true as const) : undefined, onBlur };
  return (
    <div className="flex min-w-0 flex-col p-4">
      <label htmlFor={id} className="mb-2 block text-small">
        {words}
      </label>
      <div>
        {isCodeAmount(kind, box.key) ? (
          <CodeAmount id={id} shared={shared} text={text} onChange={onChange} name={`${number ?? ""} ${main}`} />
        ) : box.type === "money" ? (
          <>
            <MoneyInput {...shared} dollars={!isAbroad(kind)} value={text} onValue={onChange} />
            {dollars && <p id={`${id}-dollars`} className="mt-1.5 text-small tabular-nums">{t("doc.in_dollars", { amount: dollars })}</p>}
            {aYear && <p id={`${id}-year`} className="mt-1.5 text-small tabular-nums">{t("doc.a_year", { percent: aYear })}</p>}
          </>
        ) : isAbroad(kind) && box.key === "country" ? (
          <CountrySelect
            {...shared}
            without={IN_THE_US}
            value={COUNTRIES.includes(text) ? text : ""}
            onChange={(event) => onChange(event.target.value)}
          />
        ) : isAbroad(kind) && box.key === "currency" ? (
          <Select {...shared} value={text} onChange={(event) => onChange(event.target.value)}>
            <option value="">{t("choose")}</option>
            {currencies.map((code) => (
              <option key={code} value={code}>
                {t("doc.currency", { code, name: currencyName(language, code) })}
              </option>
            ))}
          </Select>
        ) : isDayBox(kind, box.key) ? (
          <DateInput {...shared} value={text} onValue={onChange} className="max-w-48" />
        ) : (
          <Input
            {...shared}
            value={text}
            autoComplete="off"
            maxLength={500}
            inputMode={box.type === "int" ? "numeric" : box.type === "number" ? "decimal" : undefined}
            onChange={(event) => onChange(event.target.value)}
            className={cn(
              (box.type === "state" || box.type === "code" || box.type === "int") && "max-w-32",
              box.type === "number" && "max-w-48 tabular-nums",
            )}
          />
        )}
      </div>
      {notes}
    </div>
  );
}

/** Income goes by the average rate of the year, a balance by the last one. */
const OF_THE_YEAR = new Set(["interest", "interest_at_end", "tax_withheld"]);
/** To see a slip of the decimal point. The calculator works the figures out by itself, to the cent. */
function inDollars(typed: string, rate: string): string | undefined {
  const amount = Number(readMoney(typed) || "0") / Number(rate);
  return amount > 0 ? formatMoney(amount < 100 ? amount.toFixed(2) : String(Math.round(amount))) : undefined;
}
/** To see the interest of one year where that of the whole term belongs. */
const rateOfDeposit = (boxes: FormDraft["boxes"]) => {
  const [first, last] = [boxes.first_day, boxes.last_day].map((day) => readDay(String(day ?? "")));
  const [amount, interest] = [boxes.deposit_amount, boxes.interest_at_end].map((typed) => Number(readMoney(String(typed ?? "")) || "0"));
  return first && last && amount && interest ? percentAYear(amount, interest, first, last) : undefined;
};
const inCurrency = (dollars: number, rate: string) => formatCount(String(Math.floor(dollars * Number(rate))));

function CodeAmount({
  shared,
  text,
  onChange,
  name,
}: {
  id: string;
  shared: Pick<ComponentProps<"input">, "id" | "aria-describedby" | "aria-invalid" | "onBlur">;
  text: string;
  onChange: (value: string) => void;
  name: string;
}) {
  const { t } = useI18n();
  const { code, amount } = splitCodeAmount(text);
  const put = (nextCode: string, nextAmount: string) => onChange(`${nextCode} ${nextAmount}`.trim() && `${nextCode} ${nextAmount}`);
  return (
    <span className="grid grid-cols-[5rem_minmax(0,1fr)] gap-2">
      <Input
        {...shared}
        aria-label={t("doc.code_of", { name })}
        value={code}
        maxLength={2}
        autoComplete="off"
        placeholder={t("doc.code")}
        className="uppercase placeholder:text-small placeholder:normal-case placeholder:text-muted"
        onChange={(event) => put(event.target.value.replace(/[^A-Za-z]/g, ""), amount)}
      />
      <MoneyInput
        aria-label={t("doc.amount_of", { name })}
        aria-describedby={shared["aria-describedby"]}
        aria-invalid={shared["aria-invalid"]}
        value={amount}
        onValue={(next) => put(code, next)}
        onBlur={shared.onBlur}
      />
    </span>
  );
}

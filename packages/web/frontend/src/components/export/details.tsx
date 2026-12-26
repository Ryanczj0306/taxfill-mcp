import { useId, useState, type ReactNode } from "react";
import { Choices, Field, Input, More, Select, Suggestion } from "@/components/fields";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { keyOr, useI18n, type MessageKey } from "@/i18n";
import type { FormsView } from "@/lib/forms";
import { countries } from "@/lib/places";
import type { T } from "@/lib/text";
import { cn } from "@/lib/utils";
import { ADDRESS_STATES, addressState, BANK, isAsked, splitName, type Typed, type Where } from "./typed";

export const detailId = (name: string) => `detail-${name}`;
export const detailName = (name: string): MessageKey => keyOr(`detail.${name.split(".").at(-1)}`, "detail.first");
/** With whose it is: "Your spouse: Last name". */
export function detailWhose(t: T, names: FormsView["names"], name: string): string {
  const who = ownerOf(name);
  if (["", "address", "bank", "taxpayer"].includes(who)) return t(detailName(name));
  const called = who === "spouse" ? t("export.group.spouse") : (names[who] ?? t("person.unnamed", { n: who.replace(/\D/g, "") }));
  return t("answer.pair", { name: called, value: t(detailName(name)) });
}
/** The details as they stand below each other on this page: people, address, telephone, account. The paper has another order. */
export function inPageOrder(asked: string[]): string[] {
  const people = [...new Set(asked.map(ownerOf))].filter(isPerson);
  const groups = [...people.flatMap((person) => [person, `${person}.ip_pin`]), "address", "home_address", "spouse_address", "phone", "email", "bank"];
  const group = (name: string) => groups.indexOf(ownerOf(name) === "" || name.endsWith(".ip_pin") ? name : ownerOf(name));
  return [...asked].sort((a, b) => group(a) - group(b));
}
const ownerOf = (name: string) => (name.includes(".") ? name.split(".")[0]! : "");
const isPerson = (owner: string) => !["", "address", "bank"].includes(owner);
/** How a phone's keyboard helps: digits, an address with an @. */
const KEYS: Record<string, "numeric" | "tel" | "email"> = { tax_id: "numeric", ip_pin: "numeric", routing: "numeric", phone: "tel", email: "email" };
const HINTS: Record<string, MessageKey> = {
  tax_id: "export.tax_id.hint", occupation: "export.occupation.hint", ip_pin: "export.ip_pin.hint",
  home_address: "export.home_address.hint", spouse_address: "export.spouse_address.hint", routing: "export.bank.routing_hint", account: "export.bank.account_hint",
};
const WIDE = new Set(["street", "home_address", "spouse_address", "tax_id"]);

type Props = {
  view: Pick<FormsView, "personal" | "names">;
  typed: Typed;
  onType: (changes: Record<string, string>) => void;
  where: Where;
  onWhere: (where: Where) => void;
  wrong: Record<string, MessageKey>;
};

/** The personal details, in groups. Every one may stay empty. */
export function Details({ view, typed, onType, where, onWhere, wrong }: Props) {
  const { t, locale } = useI18n();
  const asked = view.personal.filter((name) => isAsked(name, where));
  const people = [...new Set(asked.map(ownerOf))].filter(isPerson);
  const field = (name: string) => (
    <Detail key={name} name={name} value={typed[name] ?? ""} onValue={(value) => onType({ [name]: value })} wrong={wrong[name]} />
  );
  const of = (owner: string) => asked.filter((name) => ownerOf(name) === owner);
  const has = (name: string) => asked.includes(name);
  return (
    <div className="space-y-4">
      {people.map((person) => {
        const names = of(person).filter((name) => !name.endsWith(".ip_pin"));
        const name = splitName(view.names[person]);
        const fresh = name && !typed[`${person}.first`] && !typed[`${person}.last`] && has(`${person}.first`);
        const called = view.names[person] ?? t("person.unnamed", { n: person.replace(/\D/g, "") });
        return (
          <Group
            key={person}
            title={person === "taxpayer" || person === "spouse" ? t(`export.group.${person}`) : t("export.group.dependent", { name: called })}
          >
            <p className="text-small text-muted">{t("export.names.hint")}</p>
            {fresh && (
              <Suggestion
                onClick={() => {
                  onType({ [`${person}.first`]: name.first, [`${person}.last`]: name.last });
                  document.getElementById(detailId(`${person}.first`))?.focus(); // this button goes
                }}
              >
                {t("export.names.use", { name: `${name.first} ${name.last}` })}
              </Suggestion>
            )}
            <Fields>{names.map(field)}</Fields>
            {has(`${person}.ip_pin`) &&
              (wrong[`${person}.ip_pin`] ? field(`${person}.ip_pin`) : <More summary={t("export.ip_pin.more")}>{field(`${person}.ip_pin`)}</More>)}
          </Group>
        );
      })}
      {of("address").length > 0 && (
        <Group title={t("export.group.address")}>
          <Where where={where} onWhere={onWhere} />
          <p className="text-small text-muted">{t("export.address.latin")}</p>
          <Fields>
            {of("address").map((name) =>
              name === "address.state" || name === "address.foreign_country" ? (
                <Field key={name} id={detailId(name)} label={t(detailName(name))} problem={wrong[name] && t(wrong[name])}>
                  {(ids) => (
                    <Select {...ids} autoComplete="off" value={typed[name] ?? ""} onChange={(event) => onType({ [name]: event.target.value })}>
                      <option value="">{t("export.choose")}</option>
                      {name === "address.state"
                        ? ADDRESS_STATES.map((code) => (
                            <option key={code} value={code}>
                              {addressState(t, code)}
                            </option>
                          ))
                        : countries(locale)
                            .filter(({ code }) => code !== "US")
                            .map(({ code, name: country }) => (
                              <option key={code} value={code}>
                                {country}
                              </option>
                            ))}
                    </Select>
                  )}
                </Field>
              ) : (
                field(name)
              ),
            )}
          </Fields>
          {["home_address", "spouse_address"].filter(has).map(field)}
        </Group>
      )}
      {(has("phone") || has("email")) && (
        <Group title={t("export.group.contact")}>
          <Fields>{["phone", "email"].filter(has).map(field)}</Fields>
        </Group>
      )}
      {has("bank.routing") && (
        <Group title={t("export.group.bank")}>
          <Alert>
            <p className="font-medium">{t("export.bank.warning")}</p>
            <p className="mt-1">{t("export.bank.own")}</p>
          </Alert>
          <p className="text-small text-muted">{t("export.bank.empty")}</p>
          <Fields>{BANK.filter((name) => name !== "bank.kind" && has(name)).map(field)}</Fields>
          <Kind value={typed["bank.kind"] ?? ""} onValue={(kind) => onType({ "bank.kind": kind })} wrong={wrong["bank.kind"]} />
        </Group>
      )}
    </div>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <Card role="group" aria-labelledby={id} className="space-y-4">
      <h3 id={id} className="font-semibold">
        {title}
      </h3>
      {children}
    </Card>
  );
}
const Fields = ({ children }: { children: ReactNode }) => <div className="grid gap-4 sm:grid-cols-2">{children}</div>;

function Where({ where, onWhere }: Pick<Props, "where" | "onWhere">) {
  const { t } = useI18n();
  const id = useId();
  return (
    <div>
      <p id={id} className="mb-1.5 text-small font-medium">
        {t("export.address.where")}
      </p>
      <Choices
        inline
        labelledBy={id}
        value={where}
        options={[
          { value: "us", text: t("export.address.us") },
          { value: "abroad", text: t("export.address.abroad") },
        ]}
        onPick={(next) => onWhere(next as Where)}
      />
    </div>
  );
}

function Kind({ value, onValue, wrong }: { value: string; onValue: (value: string) => void; wrong?: MessageKey }) {
  const { t } = useI18n();
  const id = detailId("bank.kind");
  return (
    <div>
      <p id={id} tabIndex={-1} className="mb-1.5 text-small font-medium outline-none">
        {t("detail.kind")}
      </p>
      <Choices
        inline
        labelledBy={id}
        value={value || null}
        options={(["checking", "savings"] as const).map((kind) => ({ value: kind, text: t(`export.bank.${kind}`) }))}
        onPick={onValue}
      />
      <div className="flex flex-wrap items-center gap-3">
        {/* A radio button cannot be taken back, and an account is all three or nothing. */}
        {value && (
          <Suggestion onClick={() => onValue("")}>{t("export.bank.clear")}</Suggestion>
        )}
        {wrong && <p className="mt-1.5 text-small text-danger">{t(wrong)}</p>}
      </div>
    </div>
  );
}

/** One field. The browser is asked not to keep, complete or correct it, and it has no name to be kept under. */
function Detail({ name, value, onValue, wrong }: { name: string; value: string; onValue: (value: string) => void; wrong?: MessageKey }) {
  const { t } = useI18n();
  const [shown, setShown] = useState(false);
  const part = name.split(".").at(-1)!;
  const secret = part === "tax_id";
  const label = t(detailName(name));
  return (
    <Field
      id={detailId(name)}
      label={label}
      hint={HINTS[part] && t(HINTS[part])}
      problem={wrong && t(wrong)}
      className={WIDE.has(part) ? "sm:col-span-2" : undefined}
    >
      {(ids) => (
        <span className="flex gap-2">
          <Input
            {...ids}
            type="text"
            inputMode={KEYS[part]}
            autoComplete="off"
            autoCorrect="off"
            autoCapitalize={part === "email" ? "none" : "off"}
            spellCheck={false}
            data-1p-ignore
            data-lpignore="true"
            maxLength={200}
            value={value}
            onChange={(event) => onValue(event.target.value)}
            // Dots, but no password field: a browser offers to save what stands in one.
            className={cn(secret && "tabular-nums", secret && !shown && "[-webkit-text-security:disc]")}
          />
          {secret && (
            <Button
              variant="outline"
              className="min-h-12 shrink-0 whitespace-nowrap"
              aria-pressed={shown}
              aria-label={t(shown ? "export.tax_id.hide_label" : "export.tax_id.show_label", { name: t(ownerLabel(name)) })}
              onClick={() => setShown(!shown)}
            >
              {t(shown ? "export.tax_id.hide" : "export.tax_id.show")}
            </Button>
          )}
        </span>
      )}
    </Field>
  );
}
const ownerLabel = (name: string): MessageKey =>
  name.startsWith("taxpayer.") ? "export.group.taxpayer" : name.startsWith("spouse.") ? "export.group.spouse" : "export.group.child";

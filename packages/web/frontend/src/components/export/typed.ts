import type { MessageKey } from "@/i18n";
import type { Blank, Personal, PersonDetails, Place } from "@/lib/forms";
import { STATES, stateKey } from "@/lib/places";
import type { T } from "@/lib/text";

/** What was typed, by the names of `FormsView.personal`. It lives in the state of one page and nowhere else: no store, no
 *  address, no title. */
export type Typed = Readonly<Record<string, string>>;
export type Where = "us" | "abroad";
/** Beside the states, the three the military has in place of one. */
export const ADDRESS_STATES = [...STATES, "AA", "AE", "AP"];
export const stateName = (t: T, code: string) => {
  if (stateKey(code) === "state.other") return t("export.state.military", { code });
  const name = t(stateKey(code));
  return name.startsWith(`${code} `) ? name : t("answer.pair", { name: code, value: name }); // the Chinese names begin with the code
};

const OF_US = ["address.state", "address.zip"];
const ABROAD = ["address.foreign_country", "address.foreign_province", "address.foreign_postal"];
export const BANK = ["bank.routing", "bank.account", "bank.kind"];
export const isAsked = (name: string, where: Where) => !(where === "us" ? ABROAD : OF_US).includes(name);
const said = (typed: Typed, name: string) => (typed[name] ?? "").trim();

/** The body of the one request. What belongs to the other kind of address stays behind. */
export function toPersonal(typed: Typed, where: Where): Personal {
  const personal: Personal = {};
  for (const [name, value] of Object.entries(typed)) {
    if (!value.trim() || !isAsked(name, where)) continue;
    const [owner = "", part] = name.split(".");
    if (part === undefined) personal[owner as "home_address" | "phone" | "email"] = value;
    else if (owner === "address") personal.address = { ...personal.address, [part]: value };
    else if (owner === "bank") personal.bank = { ...personal.bank, [part]: value };
    else personal.people = { ...personal.people, [owner]: { ...personal.people?.[owner], [part]: value } as Partial<PersonDetails> };
  }
  return personal;
}

/** What only the page can see: half an account, and an address abroad without its country. */
export function gaps(typed: Typed, where: Where): Record<string, MessageKey> {
  const wrong: Record<string, MessageKey> = {};
  if (BANK.some((name) => said(typed, name)))
    for (const name of BANK) if (!said(typed, name)) wrong[name] = "export.wrong.bank_all";
  const address = Object.keys(typed).some((name) => name.startsWith("address.") && isAsked(name, where) && said(typed, name));
  if (where === "abroad" && address && !said(typed, "address.foreign_country")) wrong["address.foreign_country"] = "export.wrong.foreign_country";
  return wrong;
}

const REASONS: Record<string, MessageKey> = {
  tax_id: "export.wrong.tax_id", ip_pin: "export.wrong.ip_pin", zip: "export.wrong.zip", state: "export.wrong.state",
  foreign_country: "export.wrong.foreign_country", email: "export.wrong.email", routing: "export.wrong.routing", account: "export.wrong.account",
};
export const whyWrong = (code: string, name: string): MessageKey =>
  code === "does_not_fit" ? "export.wrong.fit" : (REASONS[name.split(".").at(-1)!] ?? "export.wrong.latin");

/** "Quillon A. Zyzzyva" for the two fields of the form, or nothing when the form cannot print it. */
export function splitName(name: string | undefined): { first: string; last: string } | undefined {
  const found = /^([\p{Script=Latin}.'’ -]+)\s([\p{Script=Latin}'’-]+)$/u.exec(name?.trim() ?? "");
  return found ? { first: found[1]!.trim(), last: found[2]! } : undefined;
}

/** Most people have no PIN, and nobody has to give a phone number, an e-mail address or an account. */
const MAY_BE_EMPTY = /^(phone|email|bank\..*|address\.(apt|foreign_province|foreign_postal)|.*\.ip_pin)$/;
/** The details that a place on the paper takes, as `inputs` in taxfill_web/personal.py has them. */
function takes({ what }: Blank): string[] {
  if (what === "couple.full") return ["taxpayer.first", "taxpayer.last"];
  if (what.endsWith(".full")) return ["first", "last"].map((part) => what.replace("full", part));
  if (what === "address.line" || what === "address.us_line") return ["address.street", "address.city", ...OF_US, ...ABROAD];
  return [what];
}
/** What is left for the pen because nothing was typed, page by page. */
export function leftEmpty(blanks: Record<string, Blank[]>, typed: Typed, where: Where): { sheet: string; page: number; names: string[] }[] {
  const pages = new Map<string, { sheet: string; page: number; names: string[] }>();
  for (const [sheet, places] of Object.entries(blanks))
    for (const place of places) {
      if (place.why !== "personal") continue;
      const page = place.page ?? 1;
      const names = takes(place).filter((name) => isAsked(name, where) && !MAY_BE_EMPTY.test(name) && !said(typed, name));
      if (names.length === 0) continue;
      const entry = pages.get(`${sheet} ${page}`) ?? { sheet, page, names: [] };
      pages.set(`${sheet} ${page}`, { ...entry, names: [...new Set([...entry.names, ...names])] });
    }
  return [...pages.values()];
}

/** The page of a sheet on which one of its places stands. */
export const pageOf = (places: Place[] | undefined, line: string) => places?.find((place) => place.line === line)?.page ?? undefined;

import { meaningOf } from "@/components/paper-questions/card";
import { reading } from "@/i18n/en/reading";
import { keyOr, type MessageKey, type Params } from "@/i18n";
import { lineName } from "@/i18n/lines";
import { COUNTRIES, countryName } from "@/lib/places";
import type { Facts } from "./facts";

// The English of our own pages in the reader's language. The catalog has each sentence as it is printed, with names for what
// changes in it, so it is recognised by its own words and filled into the sentence of the other language.
const escaped = (text: string) => text.replace(/[.*+?^$()|[\]\\/]/g, "\\$&");
const SENTENCES = Object.entries(reading).filter(([key]) => key.startsWith("aid.")).map(([key, text]) => ({
  key: key as MessageKey,
  part: key.startsWith("aid.part."),
  looks: new RegExp(`^${escaped(text).replace(/\{(\w+)\}/g, "(?<$1>.+?)")}$`),
}));
/** As the treaties name them. */
const TREATY: Record<string, string> = { "the People's Republic of China": "CN", "the Republic of Korea": "KR" };
/** Amounts that come from papers go by their name, without a line. */
const LINES: Record<string, string> = {
  wages: "1a", "tax-exempt interest": "2a", "taxable interest": "2b", interest: "2b", "qualified dividends": "3a", "ordinary dividends": "3b", dividends: "3b",
  "adjusted gross income": "11a", "taxable income": "15", "federal income tax withheld": "25d",
};
/** The entries about banks abroad write some countries in another way than Intl does. */
const ALSO: Record<string, string> = {
  "Hong Kong": "HK", Macau: "MO", Myanmar: "MM", Turkey: "TR", "East Timor": "TL", Palestine: "PS", "Virgin Islands (UK)": "VG",
  "Democratic Republic of the Congo": "CD", "Republic of the Congo": "CG", "Turks and Caicos Is": "TC", "Saint Vincent and the Grenadines": "VC",
};
const plain = (name: string) => name.normalize("NFD").replace(/\p{M}/gu, "").replaceAll("&", "and").replaceAll("’", "'").replace(/^St\. /, "Saint ");
const english = new Intl.DisplayNames(["en"], { type: "region" });

/** One paragraph of the paper in the words of the page, or undefined where only the person's own words stand. */
export function readingOf(f: Facts, text: string): string | undefined {
  const { t, locale } = f;
  const line = (form: string, number: string) => {
    const found = lineName(form, number, f.year);
    return found && t(found.name, found.params);
  };
  /** "Tax (line 16)", "Credit for federal tax on fuels (Schedule 3, line 12)", "Federal income tax withheld (1040 25d / …)". */
  const named = (value: string) => {
    const [, form, number, other] = /\((?:(Schedule 3), )?(?:line (\w+)|1040 (\w+) \/ .+)\)$/.exec(value) ?? [];
    return number ? line(form ? "sched_3" : f.mainForm, number) : line("f1040", other ?? LINES[value.toLowerCase()] ?? "");
  };
  const said = (value: string): string => {
    const day = /^[A-Z][a-z]+ \d{1,2}, \d{4}$/.test(value) ? new Date(`${value} 12:00`) : undefined;
    if (day && !Number.isNaN(day.getTime())) return f.day([day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, "0")).join("-"));
    if (/^_+$/.test(value)) return "____________";
    if (value === "none") return t("q.none.option");
    if (value === "Yes" || value === "No") return t(value === "Yes" ? "yes" : "no");
    const country = TREATY[value] ?? ALSO[value] ?? COUNTRIES.find((code) => plain(english.of(code) ?? code) === plain(value));
    if (country) return countryName(locale, country);
    const status = keyOr(`q.filing_status.option.${value.toLowerCase().replaceAll(" ", "_")}`, "q.other.option");
    if (status !== "q.other.option") return t(status);
    return named(value) ?? find(value, true) ?? value;
  };
  /** "China and Trinidad and Tobago": the name of a country can have the word that joins them. */
  const lands = (value: string): string[] => {
    const words = value.split(" and ");
    for (let n = words.length - 1; n > 0; n--) {
      const first = words.slice(0, n).join(" and ");
      if (said(first) !== first) return [said(first), ...lands(words.slice(n).join(" and "))];
    }
    return [said(value)];
  };
  /** "Form W-2", "Forms 1099-INT and my bank account in China": what stands after "my" or "from". */
  const papers = (value: string) =>
    f.join(value.split(" and my ").map((one) => said(one.startsWith("bank account ") ? `a ${one}` : one)));
  const list = (value: string) => {
    const whole = named(value) ?? (/^(Schedule B, line|a bank account|bank accounts) /.test(value) ? said(value) : undefined);
    if (whole) return whole;
    const parts = value.split(/, (?=\D)| and /);
    return parts.length > 1 ? f.join(parts.map(said)) : said(value);
  };
  const find = (from: string, part: boolean): string | undefined => {
    for (const sentence of SENTENCES) {
      if (sentence.part !== part) continue;
      const found = sentence.looks.exec(from);
      if (!found) continue;
      // "Bank of China" is no amount.
      if (sentence.key === "aid.part.amount" && !/^[-$\d_]/.test(found.groups!.amount!)) continue;
      const params: Params = {};
      for (const [name, value] of Object.entries(found.groups ?? {})) params[name] = name === "what" || name === "kinds" ? list(value)
        : name === "paper" ? papers(value)
        : name === "countries" ? f.join(lands(value))
        // Each part has a comma of its own, and the name of a bank stays as it is on the paper.
        : name === "rates" ? value.split("; ").map(said).join(locale === "en" ? "; " : "；")
        : sentence.key === "aid.part.bank_row" ? value : said(value);
      if (sentence.key === "aid.x.row") params.label = line("f1040x", String(params.line)) ?? params.label ?? "";
      return t(sentence.key, params);
    }
    return undefined;
  };
  const [, number = "", rest = text] = /^(\d+\. )(.+)$/.exec(text) ?? [];
  const words = find(rest, false);
  const ready = meaningOf(text);
  return ready ? t(ready) : words && number + words;
}

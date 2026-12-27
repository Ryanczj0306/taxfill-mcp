import type { MessageKey } from "@/i18n";
import { keyOr } from "@/i18n";

// The codes the profile takes for a state: the 50 states, DC, five territories, and ABROAD.
export const STATES =
  "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY AS GU MP PR VI".split(
    " ",
  );
export const stateKey = (code: string): MessageKey => keyOr(`state.${code}`, "state.other");

// ISO 3166-1 alpha-2, the same list as taxfill_web/countries.py. The names come from the browser, in the page's language.
export const COUNTRIES =
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(
    " ",
  );

/** The name of a country in the page's language; one that is no code stays as it is. */
export const countryName = (locale: string, code: unknown): string =>
  COUNTRIES.includes(String(code)) ? (new Intl.DisplayNames([locale], { type: "region" }).of(String(code)) ?? String(code)) : String(code);
/** Schedule B prints the name in English, so an entry about a bank abroad keeps that one. */
export const englishCountry = (code: string): string => countryName("en", code);
/** Such a name in the page's language; one that is not in the list stays as it was typed. */
export const localCountry = (locale: string, name: string): string => {
  const code = COUNTRIES.find((one) => englishCountry(one) === name);
  return code ? countryName(locale, code) : name;
};
export function countries(locale: string): { code: string; name: string }[] {
  const names = new Intl.DisplayNames([locale], { type: "region" });
  return COUNTRIES.map((code) => ({ code, name: names.of(code) ?? code })).sort((a, b) => a.name.localeCompare(b.name, locale));
}

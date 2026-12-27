/** What was typed as an amount, as the decimal string the server takes; "" for an empty box; undefined when it could be
 *  read in more than one way. "$ 68,000.00", "68 000" and full-width digits are read, "68.000,00" and "6800,00" are not. */
export function readMoney(typed: string): string | undefined {
  const text = typed
    .normalize("NFKC")
    .replace(/[\u2010-\u2015\u2212\uFE63]/g, "-")
    .replace(/\s+/g, " ")
    .trim();
  if (text === "") return "";
  const match = /^(-?) ?\$? ?(-?)(\d{1,3}(?:,\d{3})+|\d{1,3}(?: \d{3})+|\d+)(?:\.(\d{1,2}))?$/.exec(text);
  if (!match || (match[1] && match[2])) return undefined;
  const whole = match[3]!.replace(/[, ]/g, "").replace(/^0+(?=\d)/, "");
  const cents = (match[4] ?? "").padEnd(2, "0");
  const minus = (match[1] || match[2]) && /[1-9]/.test(whole + cents) ? "-" : "";
  return `${minus}${whole}.${cents}`;
}

/** "68000.00" as printed on a form: "68,000.00". */
export function printMoney(amount: string): string {
  const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(amount);
  if (!match) return amount;
  return `${match[1]}${match[2]!.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${(match[3] ?? "").padEnd(2, "0")}`;
}

/** A number of shares, or the price of one, with up to six places: "1,250.5" is "1250.5". "" for an empty box; undefined
 *  when it cannot be read. */
export function readNumber(typed: string): string | undefined {
  const text = typed.normalize("NFKC").replace(/\s+/g, " ").trim();
  if (text === "") return "";
  const match = /^\$? ?(\d{1,3}(?:,\d{3})+|\d{1,3}(?: \d{3})+|\d+)(?:\.(\d{1,6}))?$/.exec(text);
  const whole = match?.[1]!.replace(/[, ]/g, "").replace(/^0+(?=\d)/, "");
  if (!match || !whole || whole.length > 8) return undefined;
  return match[2] === undefined ? whole : `${whole}.${match[2]}`;
}

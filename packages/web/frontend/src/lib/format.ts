// Money arrives as a decimal string and is only ever re-punctuated, never turned into a float.
export function formatMoney(amount: string, { sign = false } = {}): string {
  const match = /^([+-]?)(\d+)(?:\.(\d+))?$/.exec(amount.trim());
  if (!match) return amount;
  const [, minus, whole = "0", cents = ""] = match;
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const tail = /[1-9]/.test(cents) ? `.${cents.padEnd(2, "0")}` : "";
  const zero = /^0*$/.test(whole) && tail === "";
  const prefix = zero ? "" : minus === "-" ? "\u2212" : sign ? "+" : "";
  return `${prefix}$${grouped}${tail}`;
}

/** A number of children or steps. The forms keep it among the amounts, but it is no money. */
export const formatCount = (count: string, options?: { sign?: boolean }) => formatMoney(count, options).replace("$", "");

/** first − second, exactly, as a decimal string. Undefined when either is not an amount in dollars and cents. */
export function subtract(first: string, second: string): string | undefined {
  const [a, b] = [first, second].map((amount) => {
    const match = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(amount.trim());
    return match && BigInt(`${match[1]}${match[2]}${(match[3] ?? "").padEnd(2, "0")}`);
  });
  if (a == null || b == null) return undefined;
  const cents = a - b;
  const digits = String(cents < 0n ? -cents : cents).padStart(3, "0");
  return `${cents < 0n ? "-" : ""}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

export function isZero(amount: string): boolean {
  return /^[+-]?0*(\.0*)?$/.test(amount.trim());
}

export function formatDate(iso: string, locale: string): string {
  // A date without a time is a calendar day, not midnight UTC.
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(date);
}

/** Only an https address from the server may become a link. */
export function safeUrl(url: string): string | undefined {
  try {
    return new URL(url).protocol === "https:" ? url : undefined;
  } catch {
    return undefined;
  }
}

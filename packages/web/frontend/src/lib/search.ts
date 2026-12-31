/** An entry of a list that can be searched. `words`: other names it is found by. */
export type Choice = { code: string; name: string; words?: string[] };

/** Without case, accents, spaces and punctuation: "Côte d’Ivoire" is "cotedivoire". */
export const plain = (text: string) => text.normalize("NFKD").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/** The entries that have what was typed in a name: the same name or code first, then those that begin with it, and among
 *  equals the codes of `often`. */
export function find(all: Choice[], typed: string, often: string[] = []): Choice[] {
  const sought = plain(typed);
  const rank = ({ code, name, words = [] }: Choice) => {
    const [short, ...names] = [code, name, ...words].map(plain);
    if (short === sought || names.includes(sought)) return 0;
    if (plain(name).startsWith(sought)) return 1;
    if (names.some((word) => word.startsWith(sought))) return 2;
    return names.some((word) => word.includes(sought)) ? 3 : undefined;
  };
  return all
    .map((choice) => ({ choice, at: rank(choice) }))
    .filter((found): found is { choice: Choice; at: number } => found.at !== undefined)
    .sort((a, b) => a.at - b.at || Number(often.includes(b.choice.code)) - Number(often.includes(a.choice.code)))
    .map(({ choice }) => choice);
}

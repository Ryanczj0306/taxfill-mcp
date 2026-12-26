import type { Typed, Where } from "./typed";

/** What the export hands to the steps that follow it: where the person lives, and whether an account is on the return. In the
 *  memory of the page alone, and without the address or a number. */
export type Told = { where?: string; deposit?: boolean };
export const ABROAD = "ABROAD";
let told: { id: string; said: Told } | undefined;

export function tell(id: string, typed: Typed, where: Where, asksForAccount: boolean): void {
  const state = where === "abroad" ? ABROAD : typed["address.state"];
  told = { id, said: { where: state || undefined, deposit: asksForAccount ? Boolean(typed["bank.account"]?.trim()) : undefined } };
}
export const toldFor = (id: string): Told => (told?.id === id ? told.said : {});
export const forgetTold = () => void (told = undefined);

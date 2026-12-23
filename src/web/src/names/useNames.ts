import { createContext, useContext, useEffect } from "react";

import type { MadeBy } from "./madeBy";

/** What a record says in the place of the name of an account that was erased. */
export const FORMER_USER = "Former user";

/** The names of the accounts, by id. */
export type Names = {
  /** Null until they are read. */
  known: ReadonlyMap<string, string> | null;
  /** The ids that stay unknown after asking again: their accounts were erased. */
  erased: ReadonlySet<string>;
  /** Ask again for an id not known, such as of someone who has just joined. */
  askFor: (account: string) => void;
};

export const NamesContext = createContext<Names>({
  known: null,
  erased: new Set(),
  askFor: () => {},
});

/** The name of who made a record; null for nobody, and while it is being asked for. */
export function useNameOf(by: MadeBy | null | undefined): string | null {
  const { known, erased, askFor } = useContext(NamesContext);
  const account = by?.account ?? null;
  const unknown = account !== null && known !== null && !known.has(account);
  useEffect(() => {
    if (unknown) askFor(account);
  }, [unknown, account, askFor]);
  if (account === null) return null;
  return known?.get(account) ?? (erased.has(account) ? FORMER_USER : null);
}

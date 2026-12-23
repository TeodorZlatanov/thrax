import { createContext, useContext } from "react";

import type { SignedInAccount } from "./sessionApi";

/** What the screens know of the session; no account where one is shown without the gate. */
export const SessionContext = createContext<{
  account: SignedInAccount | null;
  /** Every request fails because sessions can't be checked, though the services run. */
  onlyAccountsDown: boolean;
}>({ account: null, onlyAccountsDown: false });

/** The account this browser is signed in to, and whether sessions can be checked. */
export function useSession() {
  return useContext(SessionContext);
}

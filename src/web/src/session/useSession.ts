import { createContext, useContext } from "react";

import type { HeldRole } from "./roles";
import type { SignedInAccount } from "./sessionApi";

/** What the screens know of the session. */
export type Session = {
  /** Null where a screen is shown without the session gate. */
  account: SignedInAccount | null;
  /** Every request fails because sessions can't be checked, though the services run. */
  onlyAccountsDown: boolean;
  /** Act as another role this account holds, in every window; resolves to whether it took. */
  actAs: (role: HeldRole) => Promise<boolean>;
  /** Ask again who is signed in, after they changed their own account. */
  checkNow: () => void;
};

export const SessionContext = createContext<Session>({
  account: null,
  onlyAccountsDown: false,
  actAs: async () => false,
  checkNow: () => {},
});

/** The session this browser is in. */
export function useSession(): Session {
  return useContext(SessionContext);
}

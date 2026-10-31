import type { ReactNode } from "react";

import type { MissionAddresses } from "./missionAddresses";
import { MissionAddressesContext } from "./useMissionAddresses";

/** Give every screen below it the services of the mission it shows. */
export function MissionAddressesProvider({
  addresses,
  children,
}: {
  addresses: MissionAddresses;
  children: ReactNode;
}) {
  return <MissionAddressesContext value={addresses}>{children}</MissionAddressesContext>;
}

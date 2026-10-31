import { createContext, useContext } from "react";

import { LIVE_ADDRESSES, type MissionAddresses } from "./missionAddresses";

/**
 * The services of the mission on screen. Outside a provider it holds the Live Mission's, so a
 * screen renders bare in a test.
 */
export const MissionAddressesContext = createContext<MissionAddresses>(LIVE_ADDRESSES);

/** The services of the mission on screen; the Live Mission's outside a provider. */
export function useMissionAddresses(): MissionAddresses {
  return useContext(MissionAddressesContext);
}

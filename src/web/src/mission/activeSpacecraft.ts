import { BALKAN_2, type Spacecraft } from "./fleetApi";

const STORAGE_KEY = "thrax.activeSpacecraft";

/**
 * The spacecraft this window last worked with, by catalogue number. Session storage keeps it
 * through a reload and apart from other windows, so two windows can work with two spacecraft.
 */
export function readActiveSpacecraft(): number {
  try {
    const saved = Number(sessionStorage.getItem(STORAGE_KEY));
    return Number.isInteger(saved) && saved > 0 ? saved : BALKAN_2.noradId;
  } catch {
    // Storage can be blocked; the window starts on BALKAN-2-SIM then, as on a first visit.
    return BALKAN_2.noradId;
  }
}

/** Remember the choice for a reload; a storage failure only loses the memory. */
export function saveActiveSpacecraft(noradId: number): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, String(noradId));
  } catch {
    // Not remembering is harmless: the choice holds until the page is reloaded.
  }
}

/** The chosen spacecraft while it flies, and BALKAN-2-SIM once it is retired or unknown. */
export function activeOf(spacecraft: readonly Spacecraft[], chosen: number): Spacecraft {
  return spacecraft.find((each) => each.noradId === chosen && each.retiredAt === null) ?? BALKAN_2;
}

const STORAGE_KEY = "thrax.orbitTracking.passFilter";

/** The pass panel's station filter: every station, or one station's id. */
export type PassFilter = { kind: "all" } | { kind: "station"; stationId: string };

export const ALL_STATIONS: PassFilter = { kind: "all" };

/**
 * The filter saved on this browser. An unreadable value, or a station that isn't in the
 * catalogue any more, falls back to every station.
 */
export function readPassFilter(knownStationIds: readonly string[]): PassFilter {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored !== null && knownStationIds.includes(stored)) {
      return { kind: "station", stationId: stored };
    }
  } catch {
    // Storage can be blocked; the default applies then.
  }
  return ALL_STATIONS;
}

/** Remember the filter for the next visit; a storage failure only loses the memory. */
export function savePassFilter(filter: PassFilter): void {
  try {
    if (filter.kind === "all") localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, filter.stationId);
  } catch {
    // Not remembering is harmless; the filter still applies for this visit.
  }
}

/** Whether a station's passes show under the filter. */
export function filterShows(filter: PassFilter, stationId: string): boolean {
  return filter.kind === "all" || filter.stationId === stationId;
}

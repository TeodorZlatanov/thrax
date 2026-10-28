const STORAGE_KEY = "thrax.orbitTracking.follow";

/** Whether the camera follows the spacecraft; on unless the operator turned it off. */
export function readFollowPreference(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== "off";
  } catch {
    // Storage can be blocked or unavailable; the default applies then.
    return true;
  }
}

/** Remember the Follow choice for the next visit; a storage failure only loses the memory. */
export function saveFollowPreference(follow: boolean): void {
  try {
    localStorage.setItem(STORAGE_KEY, follow ? "on" : "off");
  } catch {
    // Not remembering the choice is harmless; Follow still works for this visit.
  }
}

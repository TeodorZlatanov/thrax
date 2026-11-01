const STORAGE_KEY = "thrax.shell.railExpanded";

/** Whether the rail stays expanded with its labels; collapsed unless the operator expanded it. */
export function readRailExpanded(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === "on";
  } catch {
    // Storage can be blocked or unavailable; the default applies then.
    return false;
  }
}

/** Remember the rail's choice for the next visit; a storage failure only loses the memory. */
export function saveRailExpanded(expanded: boolean): void {
  try {
    localStorage.setItem(STORAGE_KEY, expanded ? "on" : "off");
  } catch {
    // Not remembering the choice is harmless; the rail still expands for this visit.
  }
}

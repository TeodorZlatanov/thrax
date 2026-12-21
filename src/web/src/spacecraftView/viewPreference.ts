const STORAGE_KEY = "thrax.commanding.view";

/** Whether Commanding shows the 3D view; on unless the Operator hid it. */
export function readViewPreference(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) !== "hidden";
  } catch {
    // Storage can be blocked or unavailable; the default applies then.
    return true;
  }
}

/** Remember the choice for the next visit; a storage failure only loses the memory. */
export function saveViewPreference(shown: boolean): void {
  try {
    localStorage.setItem(STORAGE_KEY, shown ? "shown" : "hidden");
  } catch {
    // Not remembering the choice is harmless; the view still hides for this visit.
  }
}

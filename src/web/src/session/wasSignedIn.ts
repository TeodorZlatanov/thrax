const KEY = "thrax:was-signed-in";

/** Whether this browser was signed in and hasn't signed out: if it isn't now, a session ended. */
export function wasSignedIn(): boolean {
  return localStorage.getItem(KEY) !== null;
}

/** Remember that this browser is signed in. */
export function rememberSignedIn(): void {
  localStorage.setItem(KEY, "yes");
}

/** Forget it, on signing out. */
export function forgetSignedIn(): void {
  localStorage.removeItem(KEY);
}

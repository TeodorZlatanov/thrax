/** The one place outside the page that signing in may lead to. */
const YAMCS_PATH = "/yamcs";

/**
 * Where to go after signing in, from the page's address: null stays on the page, which shows the
 * screen its path names. Only Yamcs's web interface is outside the page. Anything else in `then`
 * is ignored, so a crafted link can't lead away from Thrax.
 */
export function addressAfterSignIn(location: { search: string; origin: string }): string | null {
  const then = new URLSearchParams(location.search).get("then");
  if (then === null || !URL.canParse(then, location.origin)) return null;
  const address = new URL(then, location.origin);
  const isYamcs = address.pathname === YAMCS_PATH || address.pathname.startsWith(`${YAMCS_PATH}/`);
  if (address.origin !== location.origin || !isYamcs) return null;
  return address.pathname + address.search + address.hash;
}

/** The secret of an invitation or a password link, `/link#…`; null on any other address. */
export function linkTokenOf(location: { pathname: string; hash: string }): string | null {
  return location.pathname === "/link" ? location.hash.slice(1) : null;
}

type Listener = () => void;

const refused = new Set<Listener>();

/** Ended sessions answer 401; the proxy answers 502 and 503 when it can't ask about a session. */
const ABOUT_THE_SESSION = new Set([401, 502, 503]);

/** Hear of each request that may have failed for want of a session, until the answer is called. */
export function onRefused(listener: Listener): () => void {
  refused.add(listener);
  return () => {
    refused.delete(listener);
  };
}

/**
 * `fetch`, for every request to Thrax's services and Yamcs. One that may have failed for want
 * of a session is told to the session gate, which checks it and asks to sign in again.
 */
export async function askThrax(url: string, init?: RequestInit): Promise<Response> {
  const response = await (init === undefined ? fetch(url) : fetch(url, init));
  if (ABOUT_THE_SESSION.has(response.status)) for (const listener of refused) listener();
  return response;
}

import { type ReactNode, useCallback, useMemo, useState } from "react";

import { usePoll } from "../polling/usePoll";
import { ACCOUNTS_URL } from "../session/sessionApi";
import { useSession } from "../session/useSession";
import { NamesContext } from "./useNames";

const NAMES_URL = `${ACCOUNTS_URL}/names`;
// A changed name shows within this; one's own, and somebody new's, at once.
const NAMES_POLL_MS = 30_000;

/** One answer: a new object each time, whose text changes only when a name does. */
type Answer = { text: string };

function parseNames(body: unknown): Answer {
  if (!Array.isArray(body)) throw new Error("Not names");
  const known = body.map((each: { id?: unknown; name?: unknown } | null) => {
    if (typeof each?.id !== "string" || typeof each.name !== "string") {
      throw new Error("Not a name");
    }
    return [each.id, each.name] as const;
  });
  return { text: JSON.stringify(known) };
}

/** Reads everyone's name, so a record that keeps an account shows the name it has now. */
export function NamesProvider({ children }: { children: ReactNode }) {
  const { account } = useSession();
  const [asked, setAsked] = useState<ReadonlySet<string>>(new Set());
  const poll = usePoll(NAMES_URL, NAMES_POLL_MS, parseNames, {
    refreshKey: `${account?.name} ${asked.size}`,
  });
  const { latest } = poll;
  // An id asked for is erased once an answer that came after the question lacks it too.
  const [answered, setAnswered] = useState<{ latest: Answer | null; asked: ReadonlySet<string> }>({
    latest: null,
    asked: new Set(),
  });
  if (latest !== answered.latest) setAnswered({ latest, asked });

  const askFor = useCallback(
    (id: string) => setAsked((before) => (before.has(id) ? before : new Set([...before, id]))),
    [],
  );
  const text = latest?.text ?? null;
  // Keyed by what they say, so the screens redraw when a name changes, not at every poll.
  const known = useMemo(
    () => (text === null ? null : new Map(JSON.parse(text) as [string, string][])),
    [text],
  );
  const erased = answered.asked;
  const names = useMemo(() => ({ known, erased, askFor }), [known, erased, askFor]);
  return <NamesContext value={names}>{children}</NamesContext>;
}

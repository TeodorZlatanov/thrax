import { createContext, useContext, useEffect } from "react";

/** The run that just ended, handed to the Live Mission's screens once; null otherwise. */
export const EndedRunContext = createContext<{ runId: number | null; seen: () => void }>({
  runId: null,
  seen: () => {},
});

/** Call `open` once with the run that just ended, as the screens return to the Live Mission. */
export function useRunEnding(open: (runId: number) => void): void {
  const { runId, seen } = useContext(EndedRunContext);
  useEffect(() => {
    if (runId === null) return;
    seen();
    open(runId);
  }, [runId, seen, open]);
}

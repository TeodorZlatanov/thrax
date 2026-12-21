import { useState } from "react";

/** How the drawing stands: the words beside it say so. */
export type Drawing = "loading" | "drawn" | "unsupported" | "stopped";

/** The drawing's state, and another try after it stopped. */
export function useDrawing() {
  const [drawing, setDrawing] = useState<Drawing>("loading");
  const [attempt, setAttempt] = useState(0);
  const retry = () => {
    setDrawing("loading");
    setAttempt((count) => count + 1);
  };
  return { drawing, setDrawing, attempt, retry };
}

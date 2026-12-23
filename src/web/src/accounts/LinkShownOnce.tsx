import { useEffect, useRef, useState } from "react";

import { formatUtcDayAndMinute } from "../passes/passTimes";
import type { NewLink } from "./accountsApi";

const COPIED_FOR_MS = 2_000;

/** A link just made, the one time it is shown, with Copy. */
export function LinkShownOnce({ link, label }: { link: NewLink; label: string }) {
  const field = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!copied) return undefined;
    const timer = setTimeout(() => setCopied(false), COPIED_FOR_MS);
    return () => clearTimeout(timer);
  }, [copied]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link.address);
      setFailed(false);
      setCopied(true);
    } catch {
      // The browser may refuse; the link is then selected for the keyboard's own copy.
      setFailed(true);
      field.current?.select();
    }
  };

  return (
    <div className="link-once">
      <div className="link-once-row">
        <input
          ref={field}
          className="field-input mono"
          aria-label={label}
          readOnly
          value={link.address}
          onFocus={(event) => event.target.select()}
        />
        <button type="button" className="button" onClick={() => void copy()}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <p className="field-help" role="status">
        {failed && "The browser didn't copy it. It is selected: copy it with Ctrl+C. "}
        It works once, until {formatUtcDayAndMinute(link.expiresAt)} UTC. You won&apos;t see it
        again.
      </p>
    </div>
  );
}

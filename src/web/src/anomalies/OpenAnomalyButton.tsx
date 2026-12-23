import { useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { openAnomaly } from "./anomaliesApi";
import type { AnomalyStart } from "./anomaliesView";
import { useActsAs } from "../session/roles";

type OpenAnomalyButtonProps = {
  /** The Anomaly to open, worked out when clicked. */
  start: () => AnomalyStart;
  /** What it is opened from, for the button's accessible name: "BAT_SOC". */
  subject: string;
  disabled: boolean;
  onOpened: (number: number) => void;
};

/** Open Anomaly, on S9's rows and S11's entries: opens one prefilled, then S12 on it. */
export function OpenAnomalyButton({ start, subject, disabled, onOpened }: OpenAnomalyButtonProps) {
  const addresses = useMissionAddresses();
  const isOperator = useActsAs("operator");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <>
      <button
        type="button"
        className="button small row-action"
        disabled={disabled || sending || !isOperator}
        aria-label={`Open an Anomaly from ${subject}`}
        onClick={() => {
          const { title, links, views } = start();
          setSending(true);
          setProblem(null);
          openAnomaly(addresses, title, "", links, views)
            .then((anomaly) => onOpened(anomaly.number))
            .catch((error: unknown) => setProblem((error as Error).message))
            .finally(() => setSending(false));
        }}
      >
        Open Anomaly
      </button>
      {problem && (
        <span className="open-anomaly-problem" role="alert">
          {problem}
        </span>
      )}
    </>
  );
}

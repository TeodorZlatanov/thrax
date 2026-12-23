import { useState } from "react";

import type { CommandingContactView } from "../commanding/commandingView";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import type { MissionAddresses } from "../mission/missionAddresses";
import { isLost, type Poll } from "../polling/usePoll";
import { sendPlanCommands } from "./payloadCommands";
import { capturedText } from "./payloadView";
import { captureRows, outcomeChip, spaceLine, uplinkBlocked, uplinkConfirmation } from "./planView";
import {
  type EndingMode,
  type ImagingPlans,
  recordUplink,
  removeCapture,
  setEnding,
} from "./plansApi";
import { Skeleton } from "./Skeleton";
import { OnlyFor } from "../session/OnlyFor";

type ImagingPlanCardProps = {
  addresses: MissionAddresses;
  plans: Poll<ImagingPlans>;
  contact: CommandingContactView;
  nowMs: number;
  /** The plans changed here: ask again now. */
  onChanged: () => void;
};

/** S15's Imaging Plan card: the Draft, its checks and Uplink plan, then the uplinked plans. */
export function ImagingPlanCard({
  addresses,
  plans,
  contact,
  nowMs,
  onChanged,
}: ImagingPlanCardProps) {
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [line, setLine] = useState<string | null>(null);
  const draft = plans.latest?.draft ?? null;
  const blocked = draft === null ? null : uplinkBlocked(draft);
  const sendNow = contact.sendBlocked === null;

  const act = async (change: () => Promise<unknown>) => {
    try {
      await change();
      setLine(null);
    } catch (error) {
      setLine((error as Error).message);
    }
    onChanged();
  };

  const uplink = async () => {
    setConfirming(false);
    if (draft === null) return;
    setSending(true);
    try {
      const ids = await sendPlanCommands(addresses, draft.commands, sendNow);
      await recordUplink(addresses, ids);
      setLine(
        sendNow
          ? `${ids.length} Commands sent to the Onboard Schedule.`
          : `${ids.length} Commands wait in the next-pass queue.`,
      );
    } catch (error) {
      setLine((error as Error).message);
    }
    setSending(false);
    onChanged();
  };

  const confirmation = draft === null ? null : uplinkConfirmation(draft, sendNow);

  return (
    <section
      className={`surface card imaging-plan${isLost(plans) ? " greyed" : ""}`}
      aria-labelledby="imaging-plan-title"
    >
      <div className="card-head">
        <h3 id="imaging-plan-title">Imaging Plan</h3>
      </div>
      {draft === null ? (
        isLost(plans) ? (
          <p className="muted" role="status">
            The ops service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={3} />
        )
      ) : (
        <>
          {draft.captures.length === 0 ? (
            <p className="muted">
              No captures yet. Open an Area of Interest and click Add to plan.
            </p>
          ) : (
            <ul className="capture-rows">
              {captureRows(draft, nowMs).map((row) => (
                <li key={row.id} className={row.marked ? "marked" : undefined}>
                  <span className="capture-head">
                    <span>{row.area}</span>
                    <span className="mono">{row.when}</span>
                  </span>
                  <span className="muted capture-detail">
                    {row.bands} · {row.size} · <span className="mono">{row.slew}</span>
                  </span>
                  <OnlyFor role="operator">
                    <button
                      type="button"
                      className="button small"
                      aria-label={`Remove ${row.area} at ${row.when}`}
                      onClick={() => void act(() => removeCapture(addresses, row.id))}
                    >
                      Remove
                    </button>
                  </OnlyFor>
                </li>
              ))}
            </ul>
          )}
          <OnlyFor role="operator">
            <fieldset className="plan-ending">
              <legend>Then</legend>
              {(["NADIR", "SUN"] satisfies EndingMode[]).map((mode) => (
                <label key={mode}>
                  <input
                    type="radio"
                    name="plan-ending"
                    value={mode}
                    checked={draft.ending_adcs_mode === mode}
                    onChange={() => void act(() => setEnding(addresses, mode))}
                  />
                  {mode}
                </label>
              ))}
            </fieldset>
          </OnlyFor>
          <p className="plan-space mono">{spaceLine(draft)}</p>
          <div className="plan-uplink">
            <OnlyFor role="operator">
              <button
                type="button"
                className="button primary"
                disabled={blocked !== null || sending}
                onClick={() => setConfirming(true)}
              >
                Uplink plan
              </button>
            </OnlyFor>
            {blocked !== null && (
              <span className="plan-blocked" role="status">
                {blocked}
              </span>
            )}
          </div>
          {line && (
            <p className="muted plan-line" role="status">
              {line}
            </p>
          )}
          {plans.latest !== null && plans.latest.uplinked.length > 0 && (
            <div className="uplinked-plans">
              <h4>Uplinked</h4>
              {plans.latest.uplinked.map((plan) => (
                <div key={plan.id} className="uplinked-plan">
                  <p className="muted">
                    {plan.uplinked_at === null ? "" : capturedText(plan.uplinked_at)} · then{" "}
                    {plan.ending_adcs_mode}
                  </p>
                  <ul className="capture-rows">
                    {plan.captures.map((capture) => {
                      const chip = outcomeChip(capture);
                      return (
                        <li key={capture.id}>
                          <span className="capture-head">
                            <span>{capture.area_name}</span>
                            <span className="mono">{capturedText(capture.capture_at)}</span>
                          </span>
                          <span className={`chip ${chip.tone}`}>{chip.text}</span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </>
      )}
      {confirming && confirmation !== null && (
        <ConfirmDialog
          to={addresses.spacecraft}
          title={confirmation.title}
          confirm="Uplink plan"
          onConfirm={() => void uplink()}
          onCancel={() => setConfirming(false)}
        >
          <p>{confirmation.body}</p>
        </ConfirmDialog>
      )}
    </section>
  );
}

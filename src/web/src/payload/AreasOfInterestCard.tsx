import { useState } from "react";

import { Select } from "../controls/Select";
import { type MissionAddresses, spacecraftAddresses } from "../mission/missionAddresses";
import { SpacecraftName } from "../mission/SpacecraftName";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useScenarioRun } from "../mission/useScenarioRun";
import { isLost, usePoll } from "../polling/usePoll";
import { usePollEach } from "../polling/usePollEach";
import type { Bands } from "./payloadApi";
import { Skeleton } from "./Skeleton";
import { opportunitiesUrl, parseOpportunities, parseTargets, targetsUrl } from "./targetsApi";
import { areaRows, earlierOpportunity, noOpportunityText } from "./targetsView";
import { OnlyFor } from "../session/OnlyFor";

// The files are read once at start, and the opportunities change only with a new element set.
const TARGETS_POLL_MS = 60_000;
const OPPORTUNITIES_POLL_MS = 30_000;

const BANDS_OPTIONS = [
  { value: "PAN", label: "PAN" },
  { value: "ALL", label: "ALL" },
] satisfies { value: Bands; label: string }[];

type AreasOfInterestCardProps = {
  addresses: MissionAddresses;
  nowMs: number;
  /** The Imaging Opportunities the Draft already captures, by id. */
  planned: ReadonlySet<string>;
  /** Add a capture of an opportunity to the Draft; rejects with the reason it can't. */
  onAdd: (opportunityId: string, bands: Bands) => Promise<void>;
};

/** S15's Areas of Interest card: each place, its next Imaging Opportunity, and the next 7 days. */
export function AreasOfInterestCard({
  addresses,
  nowMs,
  planned,
  onAdd,
}: AreasOfInterestCardProps) {
  const targets = usePoll(targetsUrl(addresses), TARGETS_POLL_MS, parseTargets, {
    refreshKey: addresses.mission,
  });
  const opportunities = usePoll(
    opportunitiesUrl(addresses),
    OPPORTUNITIES_POLL_MS,
    parseOpportunities,
    { refreshKey: addresses.mission },
  );
  const fleet = useFleet();
  const inScenario = useScenarioRun() !== null;
  const others = inScenario
    ? []
    : flyingOf(fleet).filter(
        (each) => each.hasImager && each.noradId !== addresses.spacecraft.noradId,
      );
  const theirs = usePollEach(
    others.map((each) => ({
      key: each.mission,
      url: opportunitiesUrl(spacecraftAddresses(each)),
    })),
    OPPORTUNITIES_POLL_MS,
    parseOpportunities,
    { partial: true },
  );
  const otherAnswers = others.flatMap((spacecraft) => {
    const answer = theirs.latest?.find((each) => each.key === spacecraft.mission)?.answer;
    return answer ? [{ spacecraft, answer }] : [];
  });
  const [open, setOpen] = useState<string | null>(null);
  const [bands, setBands] = useState<Record<string, Bands>>({});
  const [line, setLine] = useState<string | null>(null);

  const add = async (opportunityId: string) => {
    try {
      await onAdd(opportunityId, bands[opportunityId] ?? "PAN");
      setLine(null);
    } catch (error) {
      setLine((error as Error).message);
    }
  };
  const lost = isLost(targets) || isLost(opportunities);

  return (
    <section
      className={`surface card areas-of-interest${lost ? " greyed" : ""}`}
      aria-labelledby="areas-title"
    >
      <div className="card-head">
        <h3 id="areas-title">Areas of Interest</h3>
      </div>
      {targets.latest === null ? (
        isLost(targets) ? (
          <p className="muted" role="status">
            Flight Dynamics isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={3} />
        )
      ) : (
        <>
          {targets.latest.areas.length === 0 && (
            <p className="muted">No Areas of Interest. Add one in operations/targets/.</p>
          )}
          <ul className="area-rows">
            {areaRows(targets.latest, opportunities.latest, nowMs).map((row) => {
              const expanded = open === row.area.id;
              const earlier = earlierOpportunity(row.area.id, row.next, otherAnswers, nowMs);
              return (
                <li key={row.area.id}>
                  <button
                    type="button"
                    className="area-row"
                    aria-expanded={expanded}
                    aria-controls={`opportunities-${row.area.id}`}
                    onClick={() => setOpen(expanded ? null : row.area.id)}
                  >
                    <span className="area-name">
                      {row.area.name}
                      <span className="chip">Priority {row.area.priority}</span>
                    </span>
                    {row.next === null ? (
                      <span className="muted">{noOpportunityText(opportunities.latest)}</span>
                    ) : (
                      <span className="area-next">
                        <span className="mono">
                          {row.next.when} · {row.next.countdown}
                        </span>
                        <span className="muted">
                          {row.next.offNadir} · {row.next.sun}
                        </span>
                      </span>
                    )}
                    {earlier && (
                      <span className="area-earlier">
                        <SpacecraftName spacecraft={earlier.spacecraft} /> passes it first,{" "}
                        <span className="mono">{earlier.when}</span>
                      </span>
                    )}
                  </button>
                  {expanded && (
                    <div id={`opportunities-${row.area.id}`} className="area-detail">
                      {row.area.note && <p className="muted">{row.area.note}</p>}
                      {row.opportunities.length === 0 ? (
                        <p className="muted">{noOpportunityText(opportunities.latest)}</p>
                      ) : (
                        <ul className="opportunity-rows">
                          {row.opportunities.map((each) => {
                            const id = each.opportunity.id;
                            return (
                              <li key={id}>
                                <span className="mono">{each.when}</span>
                                <span className="muted">{each.countdown}</span>
                                <span>{each.offNadir}</span>
                                <span>{each.sun}</span>
                                {planned.has(id) ? (
                                  <span className="chip info">In the plan</span>
                                ) : (
                                  <span className="opportunity-add">
                                    <Select
                                      label={`Bands for ${row.area.name} at ${each.when}`}
                                      labelDisplay="hidden"
                                      value={bands[id] ?? "PAN"}
                                      options={BANDS_OPTIONS}
                                      onChange={(value) => setBands({ ...bands, [id]: value })}
                                    />
                                    <OnlyFor role="operator">
                                      <button
                                        type="button"
                                        className="button small"
                                        onClick={() => void add(id)}
                                      >
                                        Add to plan
                                      </button>
                                    </OnlyFor>
                                  </span>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {line && (
            <p className="plan-blocked" role="status">
              {line}
            </p>
          )}
          {targets.latest.problems.length > 0 && (
            <ul className="area-problems">
              {targets.latest.problems.map((each) => (
                <li key={each.file}>
                  <span className="mono">{each.file}</span>: {each.problem}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

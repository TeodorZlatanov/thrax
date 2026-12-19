import { spacecraftAddresses } from "../mission/missionAddresses";
import type { Spacecraft } from "../mission/fleetApi";
import { type KeyedRequest, usePollEach } from "../polling/usePollEach";
import { isRecord } from "../telemetry/yamcsApi";
import { isLost, usePoll } from "../polling/usePoll";

const STEPS_POLL_MS = 2_000;

/** How far one part of a spacecraft has got. */
export type StepState = "ready" | "waiting" | "failed";

/** One part a new spacecraft needs before it can be worked with. */
export type StartStep = { name: string; state: StepState; problem: string | null };

type YamcsStatus = { noradId: number; ready: boolean; problem: string | null };

/** Check the ops service's word on each spacecraft's Yamcs instance. */
export function parseFleetStatus(body: unknown): YamcsStatus[] {
  if (!Array.isArray(body)) throw new Error("Not a fleet status");
  return body.map((each: unknown) => {
    if (
      !isRecord(each) ||
      typeof each.norad_id !== "number" ||
      typeof each.ready !== "boolean" ||
      (each.problem !== null && typeof each.problem !== "string")
    ) {
      throw new Error("Not a fleet status");
    }
    return { noradId: each.norad_id, ready: each.ready, problem: each.problem };
  });
}

const parseAny = (body: unknown) => body;

/**
 * What each of `spacecraft` needs to fly, and whether it is there yet, by catalogue number. Every
 * service picks a new spacecraft up by itself, so this only watches them. Empty until the first
 * answers, when nothing can be said yet.
 */
export function useStartSteps(spacecraft: readonly Spacecraft[]): ReadonlyMap<number, StartStep[]> {
  const answers = usePollEach(
    spacecraft.flatMap((each): KeyedRequest[] => {
      const { flightDynamics, sim, stations } = spacecraftAddresses(each);
      return [
        { key: `${each.noradId} orbit`, url: `${flightDynamics}/health` },
        { key: `${each.noradId} simulator`, url: `${sim}/clock` },
        { key: `${each.noradId} stations`, url: `${stations}/contact` },
      ];
    }),
    STEPS_POLL_MS,
    parseAny,
    { partial: true },
  );
  const yamcs = usePoll("/api/ops/fleet-status", STEPS_POLL_MS, parseFleetStatus);
  const asking =
    (answers.latest === null && !isLost(answers)) || (yamcs.latest === null && !isLost(yamcs));
  if (asking) return new Map();
  return new Map(
    spacecraft.map((each): [number, StartStep[]] => {
      const answered = (part: string): StepState => {
        const found = answers.latest?.find((answer) => answer.key === `${each.noradId} ${part}`);
        return found && !found.lost ? "ready" : "waiting";
      };
      const instance = yamcs.latest?.find((status) => status.noradId === each.noradId);
      let yamcsState: StepState = "waiting";
      // BALKAN-2-SIM's instance is Yamcs's own, so the ops service has nothing to say of it.
      if (!each.canRetire || instance?.ready) yamcsState = "ready";
      else if (instance?.problem) yamcsState = "failed";
      return [
        each.noradId,
        [
          { name: "Orbit", state: answered("orbit"), problem: null },
          { name: "Simulator", state: answered("simulator"), problem: null },
          { name: "Station link", state: answered("stations"), problem: null },
          { name: "Yamcs", state: yamcsState, problem: instance?.problem ?? null },
        ],
      ];
    }),
  );
}

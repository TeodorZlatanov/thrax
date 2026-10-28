import type { NoOrbitData } from "../orbit/flightDynamicsApi";
import type { PredictionsComputing } from "../passes/passesApi";

/** One eclipse as `GET /api/fd/eclipses` lists it: into the Earth's shadow, and out. */
export type EclipseSummary = { entry: string; exit: string; duration_s: number };

/** `GET /api/fd/eclipses`: the eclipses still to end within 24 hours of the Sim Clock time. */
export type EclipseList = {
  kind: "eclipses";
  sim_clock_utc: string;
  element_set_epoch: string;
  eclipses: EclipseSummary[];
};

/** Every answer `GET /api/fd/eclipses` gives. */
export type EclipsesAnswer = EclipseList | PredictionsComputing | NoOrbitData;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/** Whether a value has the shape of one eclipse. */
export function isEclipse(value: unknown): value is EclipseSummary {
  return (
    isRecord(value) &&
    typeof value.entry === "string" &&
    typeof value.exit === "string" &&
    Number.isFinite(value.duration_s)
  );
}

/** Check the shape of an eclipses response; throws when it isn't one. */
export function parseEclipses(body: unknown): EclipsesAnswer {
  if (isRecord(body)) {
    if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
      return body as NoOrbitData;
    }
    if (body.kind === "computing" && typeof body.sim_clock_utc === "string") {
      return body as PredictionsComputing;
    }
    if (
      body.kind === "eclipses" &&
      typeof body.sim_clock_utc === "string" &&
      typeof body.element_set_epoch === "string" &&
      Array.isArray(body.eclipses) &&
      body.eclipses.every(isEclipse)
    ) {
      return body as EclipseList;
    }
  }
  throw new Error("Flight Dynamics sent an unexpected eclipses response");
}

/** One reading of the Sim Clock, as `GET /clock` returns it: the Live Mission's, or a run's. */
export type ClockReading =
  | { utc: string; day_of_year: number; mode: "live" }
  | {
      utc: string;
      day_of_year: number;
      mode: "scenario";
      /** The speed the Instructor chose. */
      speed: number;
      /** 0 while paused, 1 while a Pass holds the clock, `speed` otherwise. */
      speed_in_force: number;
      paused: boolean;
      held: boolean;
    };

/** Format a reading as the top bar shows it: `DOY 301 · 14:05:09`. */
export function formatSimClock(reading: ClockReading): string {
  const time = reading.utc.slice(11, 19);
  const dayOfYear = String(reading.day_of_year).padStart(3, "0");
  return `DOY ${dayOfYear} · ${time}`;
}

/** The browser's own UTC as a clock reading, shown while the Sim Clock feed is lost. */
export function browserClockReading(now: Date): ClockReading {
  const startOfYear = Date.UTC(now.getUTCFullYear(), 0, 1);
  const dayOfYear = Math.floor((now.getTime() - startOfYear) / 86_400_000) + 1;
  return { utc: now.toISOString(), day_of_year: dayOfYear, mode: "live" };
}

/** Check the shape of a `/clock` answer; throws when it isn't one, as an idle Simulator's isn't. */
export function parseClockReading(body: unknown): ClockReading {
  const reading = body as Record<string, unknown> | null;
  if (typeof reading?.utc !== "string" || typeof reading.day_of_year !== "number") {
    throw new Error("The Simulator sent an unexpected clock reading");
  }
  if (reading.mode !== "scenario") {
    return { utc: reading.utc, day_of_year: reading.day_of_year, mode: "live" };
  }
  const { speed, speed_in_force, paused, held } = reading;
  if (
    typeof speed !== "number" ||
    typeof speed_in_force !== "number" ||
    typeof paused !== "boolean" ||
    typeof held !== "boolean"
  ) {
    throw new Error("The Simulator sent an unexpected clock reading");
  }
  return {
    utc: reading.utc,
    day_of_year: reading.day_of_year,
    mode: "scenario",
    speed,
    speed_in_force,
    paused,
    held,
  };
}

/** A run's speed as the top bar and the banner mark it: "60×", or "PAUSED". */
export function speedText(reading: ClockReading): string | null {
  if (reading.mode !== "scenario") return null;
  return reading.paused ? "PAUSED" : `${reading.speed}×`;
}

/** The banner's note while a Pass holds the run's clock: "1× during the Pass, 60× after LOS". */
export function heldText(reading: ClockReading): string | null {
  if (reading.mode !== "scenario" || !reading.held) return null;
  return `1× during the Pass, ${reading.speed}× after LOS`;
}

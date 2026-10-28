/** One reading of the Sim Clock, as `GET /api/sim/clock` returns it. */
export type ClockReading = {
  utc: string;
  day_of_year: number;
  mode: "live";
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

/** Check the shape of a `/clock` answer; throws when it isn't one. */
export function parseClockReading(body: unknown): ClockReading {
  const reading = body as Partial<ClockReading> | null;
  if (typeof reading?.utc !== "string" || typeof reading.day_of_year !== "number") {
    throw new Error("The Simulator sent an unexpected clock reading");
  }
  return reading as ClockReading;
}

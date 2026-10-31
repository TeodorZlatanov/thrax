/** A fixed stretch of time S3 plots from the archive, as a saved Telemetry view gives it. */
export type PlotRange = { startMs: number; endMs: number };

function dayAndTime(ms: number): { day: string; time: string } {
  const at = new Date(ms);
  const month = at.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return { day: `${at.getUTCDate()} ${month}`, time: at.toISOString().slice(11, 16) };
}

/** A range in words: "30 Oct 03:10 to 04:10 UTC", naming the end's day only when it differs. */
export function rangeLabel(range: PlotRange): string {
  const start = dayAndTime(range.startMs);
  const end = dayAndTime(range.endMs);
  const endText = end.day === start.day ? end.time : `${end.day} ${end.time}`;
  return `${start.day} ${start.time} to ${endText} UTC`;
}

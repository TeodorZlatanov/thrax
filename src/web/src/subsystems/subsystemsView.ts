import { capturedText, PAYLOAD_STORE_MB, sizeText } from "../payload/payloadView";
import type { LoggedPass } from "../stations/passLogApi";
import { type Contact, primeStationName } from "../telemetry/contactApi";
import { formatOffset, type OnboardOffset } from "../telemetry/onboardTime";
import { formatUptime, heaterView, storeFill } from "../telemetry/telemetryView";
import type { LimitState, TelemetrySnapshot, TelemetryValue } from "../telemetry/yamcsApi";

/** The subsystems S7 has cards for, in the grid's order. */
export type SubsystemId = "EPS" | "ADCS" | "OBC" | "COMMS" | "TCS" | "PAYLOAD";

/** A card's status chip: the worst limit state among its values; null before any value. */
export type SubsystemChip = "NOMINAL" | "WARN" | "ALARM";

/** Where clicking a card leads: S3 plotting a parameter, S4 for the radio, S15 for the imager. */
export type CardTarget =
  | { screen: "telemetry"; plot: string }
  | { screen: "ground-stations" }
  | { screen: "payload" };

/** One row of a card's key-value list; `value` is null for "No data". */
export type CardRow = { label: string; value: string | null };

/**
 * A card's Progress bar: what it measures, the reading it stands for, and its fill from 0 to 1.
 * Without a reading, `value` and `fraction` are null and the bar is empty.
 */
export type CardProgress = { label: string; value: string | null; fraction: number | null };

/** One subsystem card, decided from the newest Housekeeping. */
export type SubsystemCard = {
  id: SubsystemId;
  /** What it is, under its name: "Attitude Control". */
  what: string;
  chip: SubsystemChip | null;
  rows: CardRow[];
  /** What the Progress bar at its foot measures. */
  progress: CardProgress;
  /** The parameter its sparkline draws over the last 2 hours. */
  sparkline: string;
  target: CardTarget;
};

/** A wheel's top speed: its momentum is in proportion to its speed, so this is 100%. */
export const WHEEL_TOP_RPM = 6000;
/** The Link margin that fills COMMS's Progress bar: a strong pass, as S4 draws its bars. */
export const FULL_LINK_MARGIN_DB = 20;
/** The battery's upper WARN limit in °C, which fills TCS's Progress bar; its lower one is 0. */
export const BATTERY_WARN_HIGH_C = 45;

const RANK: Record<LimitState, number> = { none: 0, ok: 0, warn: 1, alarm: 2 };

/** The worst limit state among `values`, as a card's chip; null when none has arrived. */
export function worstLimit(values: readonly (TelemetryValue | undefined)[]): SubsystemChip | null {
  const present = values.filter((value) => value !== undefined);
  if (present.length === 0) return null;
  const worst = Math.max(...present.map((value) => RANK[value.limit]));
  return (["NOMINAL", "WARN", "ALARM"] as const)[worst];
}

/** A bar that a reading of `full` fills; `full` is named beside the reading unless it is 100%. */
function progress(
  label: string,
  reading: number | null,
  full: number,
  unit: "%" | "rpm" | "dB" | "°C",
): CardProgress {
  if (reading === null) return { label, value: null, fraction: null };
  const rounded = reading.toFixed(0);
  return {
    label,
    value: unit === "%" ? `${rounded}%` : `${rounded} of ${full} ${unit}`,
    fraction: clamp(reading / full),
  };
}

function number(snapshot: TelemetrySnapshot, name: string): number | null {
  const value = snapshot[name]?.value;
  return typeof value === "number" ? value : null;
}

function text(snapshot: TelemetrySnapshot, name: string): string | null {
  const value = snapshot[name]?.value;
  return value === undefined ? null : String(value);
}

function fixed(value: number | null, decimals: number, unit: string): string | null {
  if (value === null) return null;
  const shown = value.toFixed(decimals);
  return unit === "°" ? `${shown}°` : `${shown} ${unit}`;
}

/** The fastest wheel's speed in rpm, whichever way it turns; null before the attitude arrives. */
export function fastestWheelRpm(snapshot: TelemetrySnapshot): number | null {
  const speeds = ["RW_X", "RW_Y", "RW_Z"].map((name) => number(snapshot, name));
  if (speeds.some((speed) => speed === null)) return null;
  return Math.max(...speeds.map((speed) => Math.abs(speed ?? 0)));
}

/** How fast the body turns about any axis, in °/s: the length of the three body rates. */
export function bodyRate(snapshot: TelemetrySnapshot): number | null {
  const rates = ["RATE_X", "RATE_Y", "RATE_Z"].map((name) => number(snapshot, name));
  if (rates.some((rate) => rate === null)) return null;
  return Math.hypot(...rates.map((rate) => rate ?? 0));
}

/** The Prime station's live downlink Link margin in dB; null between passes. */
export function passLinkMargin(contact: Contact | null): number | null {
  if (contact === null || primeStationName(contact) === null) return null;
  return contact.links.find((link) => link.station_id === contact.prime)?.link_margin_db ?? null;
}

const clamp = (fraction: number) => Math.min(Math.max(fraction, 0), 1);

/**
 * COMMS's Link margin row: the Prime station's live margin during a Pass, or the last logged
 * Pass's best margin between passes, so the card says which it shows.
 */
function linkMarginRow(
  contact: Contact | null,
  lastPass: LoggedPass | null,
): { row: CardRow; marginDb: number | null } {
  const live = passLinkMargin(contact);
  if (live !== null)
    return { row: { label: "Link margin", value: fixed(live, 1, "dB") }, marginDb: live };
  if (lastPass === null)
    return { row: { label: "Link margin", value: "Between passes" }, marginDb: null };
  return {
    row: {
      label: "Last Pass margin",
      value: `${lastPass.best_link_margin_db.toFixed(1)} dB · ${lastPass.station_name}`,
    },
    marginDb: lastPass.best_link_margin_db,
  };
}

/**
 * The six cards from the newest values, the onboard time offset, the stations' contact and the
 * last logged Pass.
 */
export function subsystemCards(
  snapshot: TelemetrySnapshot,
  offset: OnboardOffset | null,
  contact: Contact | null,
  lastPass: LoggedPass | null,
  lastSbandPass: LoggedPass | null = null,
): SubsystemCard[] {
  const charge = number(snapshot, "BAT_SOC");
  const wheel = fastestWheelRpm(snapshot);
  const rate = bodyRate(snapshot);
  const uptime = number(snapshot, "OBC_UPTIME");
  const store = number(snapshot, "STORE_COUNT");
  const power = number(snapshot, "TX_POWER");
  const packets = number(snapshot, "HK_COUNT");
  const link = linkMarginRow(contact, lastPass);
  const battery = number(snapshot, "BAT_T");
  const heater = heaterView(snapshot);
  const used = number(snapshot, "PAYLOAD_USED_MB");
  const fill = number(snapshot, "PAYLOAD_FILL_PCT");
  const files = number(snapshot, "PAYLOAD_FILES");
  const lastCapture = snapshot.IMAGE_NUMBER?.generationMs;
  const chipOf = (names: string[]) => worstLimit(names.map((name) => snapshot[name]));
  return [
    {
      id: "EPS",
      what: "Electrical Power",
      chip: chipOf([
        "BAT_SOC",
        "BAT_V",
        "BAT_I",
        "SA_P",
        "SA_I",
        "BUS_P",
        "OBC_P",
        "ADCS_P",
        "UHF_P",
        "HEATER_P",
      ]),
      rows: [
        { label: "State of charge", value: fixed(charge, 1, "%") },
        { label: "Battery voltage", value: fixed(number(snapshot, "BAT_V"), 2, "V") },
        { label: "Solar input", value: fixed(number(snapshot, "SA_P"), 1, "W") },
        { label: "Bus load", value: fixed(number(snapshot, "BUS_P"), 1, "W") },
      ],
      progress: progress("State of charge", charge, 100, "%"),
      sparkline: "BAT_SOC",
      target: { screen: "telemetry", plot: "BAT_SOC" },
    },
    {
      id: "ADCS",
      what: "Attitude Control",
      chip: chipOf([
        "ADCS_MODE",
        "POINT_ERR",
        "SUN_ANGLE",
        "RATE_X",
        "RATE_Y",
        "RATE_Z",
        "RW_X",
        "RW_Y",
        "RW_Z",
      ]),
      rows: [
        { label: "Mode", value: text(snapshot, "ADCS_MODE") },
        { label: "Pointing error", value: fixed(number(snapshot, "POINT_ERR"), 2, "°") },
        { label: "Fastest wheel", value: fixed(wheel, 0, "rpm") },
        { label: "Body rate", value: fixed(rate, 2, "°/s") },
      ],
      progress: progress("Fastest wheel", wheel, WHEEL_TOP_RPM, "rpm"),
      sparkline: "POINT_ERR",
      target: { screen: "telemetry", plot: "POINT_ERR" },
    },
    {
      id: "OBC",
      what: "Onboard Computer",
      chip: chipOf(["OBC_MODE", "OBC_UPTIME", "HK_INTERVAL", "SCHEDULE_STATE", "STORE_COUNT"]),
      rows: [
        { label: "Mode", value: text(snapshot, "OBC_MODE") },
        { label: "Uptime", value: uptime === null ? null : formatUptime(uptime) },
        {
          label: "Onboard time offset",
          value: offset === null ? null : formatOffset(offset.offsetS),
        },
        { label: "Onboard store", value: store === null ? null : storeFill(store).text },
      ],
      progress: progress(
        "Onboard store",
        store === null ? null : storeFill(store).fraction * 100,
        100,
        "%",
      ),
      sparkline: "STORE_COUNT",
      target: { screen: "telemetry", plot: "STORE_COUNT" },
    },
    {
      id: "COMMS",
      what: "UHF and S-band Radios",
      chip: chipOf(["TX_STATE", "TX_POWER", "HK_COUNT", "SBAND_TX", "SBAND_P"]),
      rows: [
        { label: "Transmitter", value: text(snapshot, "TX_STATE") },
        {
          label: "S-band transmitter",
          value:
            [
              text(snapshot, "SBAND_TX"),
              typeof lastSbandPass?.best_sband_margin_db === "number"
                ? `last Pass ${lastSbandPass.best_sband_margin_db.toFixed(1)} dB · ${lastSbandPass.station_name}`
                : null,
            ]
              .filter(Boolean)
              .join(" · ") || null,
        },
        { label: "Transmit power", value: fixed(power, 1, "dBm") },
        { label: "Packets sent", value: packets === null ? null : packets.toLocaleString("en") },
        link.row,
      ],
      progress: progress(link.row.label, link.marginDb, FULL_LINK_MARGIN_DB, "dB"),
      sparkline: "TX_POWER",
      target: { screen: "ground-stations" },
    },
    {
      id: "TCS",
      what: "Thermal Control",
      chip: chipOf(["BAT_T", "OBC_T", "SA_T", "STRUCT_T"]),
      rows: [
        { label: "Battery", value: fixed(battery, 1, "°C") },
        { label: "Onboard computer", value: fixed(number(snapshot, "OBC_T"), 1, "°C") },
        { label: "Solar array", value: fixed(number(snapshot, "SA_T"), 1, "°C") },
        {
          label: "Heater",
          value: heater === null ? null : [heater.state, heater.mode].filter(Boolean).join(" · "),
        },
      ],
      progress: progress("Battery temperature", battery, BATTERY_WARN_HIGH_C, "°C"),
      sparkline: "BAT_T",
      target: { screen: "telemetry", plot: "BAT_T" },
    },
    {
      id: "PAYLOAD",
      what: "Multispectral Imager",
      chip: chipOf(["IMAGER_STATE", "PAYLOAD_USED_MB", "PAYLOAD_FILL_PCT", "PAYLOAD_FILES"]),
      rows: [
        { label: "Imager", value: text(snapshot, "IMAGER_STATE") },
        {
          label: "Payload Store",
          value:
            used === null ? null : `${sizeText(used * 1e6)} of ${sizeText(PAYLOAD_STORE_MB * 1e6)}`,
        },
        { label: "Images onboard", value: files === null ? null : files.toLocaleString("en") },
        {
          label: "Last capture",
          value:
            lastCapture === undefined
              ? "None yet"
              : capturedText(new Date(lastCapture).toISOString()),
        },
      ],
      progress: progress("Payload Store", fill, 100, "%"),
      sparkline: "PAYLOAD_FILL_PCT",
      target: { screen: "payload" },
    },
  ];
}

/** `cards` for a spacecraft with no imager, whose PAYLOAD card would read as an idle one. */
export function withoutImager(cards: readonly SubsystemCard[]): SubsystemCard[] {
  return cards.filter((card) => card.id !== "PAYLOAD");
}

/** One bucket of Yamcs's downsampled archive: its start and its mean. */
export type SparkSample = { timeMs: number; value: number };

/** The sparkline's line and area paths over `[startMs, endMs]`, in a `width` by `height` box. */
export type SparklinePaths = { line: string; area: string };

/**
 * Draw `samples` (oldest first) across the window, fitted to their own range. A gap of more than
 * two buckets breaks the line, so time between passes stays empty.
 */
export function sparklinePaths(
  samples: readonly SparkSample[],
  {
    startMs,
    endMs,
    bucketMs,
    width,
    height,
  }: {
    startMs: number;
    endMs: number;
    bucketMs: number;
    width: number;
    height: number;
  },
): SparklinePaths {
  if (samples.length === 0) return { line: "", area: "" };
  const values = samples.map((sample) => sample.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  // A flat series sits in the middle; 2 units of room keep the stroke inside the box.
  const span = high - low;
  const x = (timeMs: number) => ((timeMs - startMs) / (endMs - startMs)) * width;
  const y = (value: number) =>
    span === 0 ? height / 2 : 2 + (1 - (value - low) / span) * (height - 4);
  const runs: SparkSample[][] = [];
  for (const sample of samples) {
    const run = runs.at(-1);
    const previous = run?.at(-1);
    if (run && previous && sample.timeMs - previous.timeMs <= 2 * bucketMs) run.push(sample);
    else runs.push([sample]);
  }
  const point = (sample: SparkSample) =>
    `${x(sample.timeMs).toFixed(1)},${y(sample.value).toFixed(1)}`;
  const line = runs.map((run) => `M${run.map(point).join("L")}`).join("");
  const area = runs
    .map((run) => {
      const first = x(run[0].timeMs).toFixed(1);
      const last = x(run[run.length - 1].timeMs).toFixed(1);
      return `M${first},${height}L${run.map(point).join("L")}L${last},${height}Z`;
    })
    .join("");
  return { line, area };
}

/**
 * Check Yamcs's `/samples` answer: the downsampled buckets, oldest first. A bucket with no samples
 * (`n` 0) has no mean and is left out, so the line breaks there.
 */
export function parseSparkSamples(body: unknown): SparkSample[] {
  const entries = (body as { sample?: unknown } | null)?.sample ?? [];
  if (!Array.isArray(entries)) throw new Error("Not a samples answer");
  return entries.flatMap((entry: unknown) => {
    const bucket = entry as { time?: unknown; avg?: unknown; n?: unknown } | null;
    if (bucket?.n === 0) return [];
    const timeMs = Date.parse(String(bucket?.time));
    if (Number.isNaN(timeMs) || typeof bucket?.avg !== "number") {
      throw new Error("A sample bucket has no time or mean");
    }
    return [{ timeMs, value: bucket.avg }];
  });
}

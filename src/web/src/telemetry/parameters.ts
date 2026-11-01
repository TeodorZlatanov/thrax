/** A group of Telemetry parameters, as the latest values card lists them. */
export type ParameterGroup = "Power" | "Platform" | "ADCS" | "Thermal" | "Payload" | "Link";

/** How to show one Telemetry parameter of BALKAN-2-SIM's Housekeeping. */
export type ParameterInfo = {
  /** Its name in the XTCE database, under /BALKAN2. */
  name: string;
  label: string;
  group: ParameterGroup;
  unit: string;
  /** Decimal places for a number; uptime has its own format. */
  decimals: number;
};

/** Every Housekeeping parameter, in the order the card lists them. */
export const PARAMETERS: readonly ParameterInfo[] = [
  { name: "BAT_SOC", label: "State of charge", group: "Power", unit: "%", decimals: 1 },
  { name: "BAT_V", label: "Battery voltage", group: "Power", unit: "V", decimals: 3 },
  { name: "BAT_I", label: "Battery current", group: "Power", unit: "A", decimals: 3 },
  { name: "SA_P", label: "Solar input", group: "Power", unit: "W", decimals: 2 },
  { name: "SA_I", label: "Solar array current", group: "Power", unit: "A", decimals: 3 },
  { name: "BUS_P", label: "Bus load", group: "Power", unit: "W", decimals: 2 },
  { name: "OBC_P", label: "Onboard computer load", group: "Power", unit: "W", decimals: 2 },
  { name: "ADCS_P", label: "ADCS load", group: "Power", unit: "W", decimals: 2 },
  { name: "UHF_P", label: "UHF radio load", group: "Power", unit: "W", decimals: 2 },
  { name: "HEATER_P", label: "Heater load", group: "Power", unit: "W", decimals: 2 },
  { name: "OBC_MODE", label: "Mode", group: "Platform", unit: "", decimals: 0 },
  { name: "OBC_UPTIME", label: "Uptime", group: "Platform", unit: "", decimals: 0 },
  {
    name: "HK_INTERVAL",
    label: "Housekeeping interval",
    group: "Platform",
    unit: "s",
    decimals: 0,
  },
  { name: "STORE_COUNT", label: "Onboard store", group: "Platform", unit: "", decimals: 0 },
  { name: "ADCS_MODE", label: "ADCS mode", group: "ADCS", unit: "", decimals: 0 },
  { name: "POINT_ERR", label: "Pointing error", group: "ADCS", unit: "°", decimals: 2 },
  { name: "SUN_ANGLE", label: "Sun angle", group: "ADCS", unit: "°", decimals: 2 },
  { name: "RATE_X", label: "Body rate X", group: "ADCS", unit: "°/s", decimals: 2 },
  { name: "RATE_Y", label: "Body rate Y", group: "ADCS", unit: "°/s", decimals: 2 },
  { name: "RATE_Z", label: "Body rate Z", group: "ADCS", unit: "°/s", decimals: 2 },
  { name: "RW_X", label: "Wheel X", group: "ADCS", unit: "rpm", decimals: 0 },
  { name: "RW_Y", label: "Wheel Y", group: "ADCS", unit: "rpm", decimals: 0 },
  { name: "RW_Z", label: "Wheel Z", group: "ADCS", unit: "rpm", decimals: 0 },
  { name: "ATT_QW", label: "Quaternion W", group: "ADCS", unit: "", decimals: 4 },
  { name: "ATT_QX", label: "Quaternion X", group: "ADCS", unit: "", decimals: 4 },
  { name: "ATT_QY", label: "Quaternion Y", group: "ADCS", unit: "", decimals: 4 },
  { name: "ATT_QZ", label: "Quaternion Z", group: "ADCS", unit: "", decimals: 4 },
  { name: "BAT_T", label: "Battery temperature", group: "Thermal", unit: "°C", decimals: 1 },
  {
    name: "OBC_T",
    label: "Onboard computer temperature",
    group: "Thermal",
    unit: "°C",
    decimals: 1,
  },
  { name: "SA_T", label: "Solar array temperature", group: "Thermal", unit: "°C", decimals: 1 },
  { name: "STRUCT_T", label: "Structure temperature", group: "Thermal", unit: "°C", decimals: 1 },
  { name: "HEATER_STATE", label: "Heater", group: "Thermal", unit: "", decimals: 0 },
  { name: "IMAGER_STATE", label: "Imager", group: "Payload", unit: "", decimals: 0 },
  {
    name: "PAYLOAD_USED_MB",
    label: "Payload Store used",
    group: "Payload",
    unit: "MB",
    decimals: 0,
  },
  {
    name: "PAYLOAD_FILL_PCT",
    label: "Payload Store fill",
    group: "Payload",
    unit: "%",
    decimals: 2,
  },
  { name: "PAYLOAD_FILES", label: "Images onboard", group: "Payload", unit: "", decimals: 0 },
  { name: "TX_STATE", label: "Transmitter", group: "Link", unit: "", decimals: 0 },
  { name: "TX_POWER", label: "Transmit power", group: "Link", unit: "dBm", decimals: 1 },
  { name: "HK_COUNT", label: "Packets sent", group: "Link", unit: "", decimals: 0 },
  { name: "SBAND_TX", label: "S-band transmitter", group: "Link", unit: "", decimals: 0 },
  { name: "SBAND_P", label: "S-band load", group: "Link", unit: "W", decimals: 2 },
];

/** The four gauges at the top of the screen, each with its scale and the decimals that fit it. */
export const GAUGES = [
  { name: "BAT_SOC", label: "State of charge", unit: "%", decimals: 0, min: 0, max: 100 },
  { name: "BAT_V", label: "Battery voltage", unit: "V", decimals: 2, min: 12, max: 17 },
  { name: "SA_P", label: "Solar input", unit: "W", decimals: 1, min: 0, max: 40 },
  { name: "BUS_P", label: "Bus load", unit: "W", decimals: 1, min: 0, max: 30 },
] as const;

/**
 * Values the screens read but the table doesn't list as rows: why and when safe mode began, for
 * the header, the heater's setting, beside the heater's row, and the newest capture report's
 * Image number, whose time is the last capture's.
 */
export const MODE_PARAMETERS = [
  "SAFE_REASON",
  "SAFE_SINCE",
  "HEATER_MODE",
  "IMAGE_NUMBER",
] as const;

/** The request body for Yamcs's batch get of every parameter's latest value. */
export const BATCH_GET_BODY = JSON.stringify({
  id: [...PARAMETERS.map((parameter) => parameter.name), ...MODE_PARAMETERS].map((name) => ({
    name: `/BALKAN2/${name}`,
  })),
  fromCache: true,
});

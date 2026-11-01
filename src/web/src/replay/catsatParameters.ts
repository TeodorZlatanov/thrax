/** One of CatSat's decoded parameters, as S16 offers it: grouped as Thrax's own subsystems. */
export type CatSatParameter = {
  /** Its name in CatSat's XTCE database, under /CATSAT. */
  name: string;
  label: string;
  group: "Power" | "ADCS" | "Thermal and OBC";
  unit: string;
};

const solar = (index: number): CatSatParameter[] => [
  { name: `ACU_VIN_${index}`, label: `Solar input ${index} voltage`, group: "Power", unit: "V" },
  { name: `ACU_CIN_${index}`, label: `Solar input ${index} current`, group: "Power", unit: "mA" },
];

/** CatSat's 36 decoded parameters, in the order S16's pickers list them. */
export const CATSAT_PARAMETERS: readonly CatSatParameter[] = [
  { name: "P60_BATT_V", label: "Battery voltage (P60)", group: "Power", unit: "V" },
  { name: "P60_BATT_C", label: "Battery current (P60)", group: "Power", unit: "mA" },
  { name: "P60_BATT_MODE", label: "Battery mode (P60)", group: "Power", unit: "" },
  { name: "BPX_VBATT", label: "Battery voltage (BPX)", group: "Power", unit: "V" },
  ...[0, 1, 2, 3, 4, 5].flatMap(solar),
  { name: "ACU_MPPT_MODE", label: "MPPT mode", group: "Power", unit: "" },
  { name: "ACS_MODE", label: "ACS mode", group: "ADCS", unit: "" },
  { name: "SUNS_XNEG", label: "Sun sensor X−", group: "ADCS", unit: "" },
  { name: "SUNS_XPOS", label: "Sun sensor X+", group: "ADCS", unit: "" },
  { name: "SUNS_YNEG", label: "Sun sensor Y−", group: "ADCS", unit: "" },
  { name: "SUNS_YPOS", label: "Sun sensor Y+", group: "ADCS", unit: "" },
  { name: "SUNS_ZPOS", label: "Sun sensor Z+", group: "ADCS", unit: "" },
  { name: "BDOT_RATE_1", label: "B-dot rate, filter 1", group: "ADCS", unit: "" },
  { name: "BDOT_RATE_2", label: "B-dot rate, filter 2", group: "ADCS", unit: "" },
  { name: "ADCS_BOOT_CNT", label: "ADCS boot count", group: "ADCS", unit: "" },
  { name: "BPX_TEMP", label: "Battery temperature 1", group: "Thermal and OBC", unit: "°C" },
  { name: "BATT_TEMP_2", label: "Battery temperature 2", group: "Thermal and OBC", unit: "°C" },
  { name: "BATT_TEMP_3", label: "Battery temperature 3", group: "Thermal and OBC", unit: "°C" },
  { name: "BATT_TEMP_4", label: "Battery temperature 4", group: "Thermal and OBC", unit: "°C" },
  {
    name: "OBC_TEMP_MCU",
    label: "Onboard computer temperature",
    group: "Thermal and OBC",
    unit: "°C",
  },
  {
    name: "MET_CAM_TEMP",
    label: "Meteor camera temperature",
    group: "Thermal and OBC",
    unit: "°C",
  },
  { name: "HD_CAM_TEMP", label: "HD camera temperature", group: "Thermal and OBC", unit: "°C" },
  {
    name: "OBC_BOOT_CNT",
    label: "Onboard computer boot count",
    group: "Thermal and OBC",
    unit: "",
  },
  { name: "P60_BOOT_CNT", label: "P60 boot count", group: "Thermal and OBC", unit: "" },
  { name: "OBC_CLOCK", label: "Onboard clock", group: "Thermal and OBC", unit: "s" },
];

/** The picker's options, each led by its group: "Power · Battery voltage (P60)". */
export function parameterOptions(): { value: string; label: string }[] {
  return CATSAT_PARAMETERS.map((each) => ({
    value: each.name,
    label: `${each.group} · ${each.label}`,
  }));
}

/** A parameter by its name; the first, the P60 battery voltage, for a name it doesn't know. */
export function catsatParameter(name: string): CatSatParameter {
  return CATSAT_PARAMETERS.find((each) => each.name === name) ?? CATSAT_PARAMETERS[0];
}

/** The four plots S16 opens with: the battery, a solar input, the ACS mode, a temperature. */
export const FIRST_PLOTS = ["P60_BATT_V", "ACU_CIN_0", "ACS_MODE", "BPX_TEMP"] as const;

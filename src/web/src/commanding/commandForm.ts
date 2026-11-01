import { parseTimeText } from "../clock/timeText";
import type { CommandArgument, LibraryCommand } from "./commandingApi";

/** How a time argument is written, in its helper text and its problem. */
const TIME_EXAMPLE = "2026-10-30 03:00:00";

/** The Operator's entries in a Command's form, by argument name, as typed or chosen. */
export type FormValues = Readonly<Record<string, string>>;

/** An argument's label: its name in words, "Mode" for `mode`. */
export function argumentLabel(argument: CommandArgument): string {
  const words = argument.name.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The helper text under an argument's label: its unit and valid range, or how to write a time. */
export function argumentHelp(argument: CommandArgument): string | null {
  if (argument.kind === "enumeration") return null;
  if (argument.kind === "time") return `As on the Telemetry plot, such as ${TIME_EXAMPLE}`;
  const unit = argument.unit ? ` ${argument.unit}` : "";
  return `${argument.min} to ${argument.max}${unit}`;
}

/** What is wrong with an argument's value, as the line under its field says it; null if nothing. */
export function argumentProblem(argument: CommandArgument, value: string): string | null {
  if (argument.kind === "enumeration") {
    return argument.choices.includes(value) ? null : `Enter a ${argumentLabel(argument)}`;
  }
  if (argument.kind === "time") {
    return parseTimeText(value) === null ? `Enter a time as ${TIME_EXAMPLE}` : null;
  }
  const number = Number(value.trim());
  const valid =
    value.trim() !== "" &&
    (argument.kind === "decimal" ? Number.isFinite(number) : Number.isInteger(number)) &&
    number >= argument.min &&
    number <= argument.max;
  const unit = argument.unit ? ` ${argument.unit}` : "";
  return valid ? null : `Enter a value from ${argument.min} to ${argument.max}${unit}`;
}

/** Every argument's problem, by name; empty when the Command can go. */
export function formProblems(
  command: Pick<LibraryCommand, "arguments">,
  values: FormValues,
): Record<string, string> {
  const problems: Record<string, string> = Object.fromEntries(
    command.arguments.flatMap((argument) => {
      const problem = argumentProblem(argument, values[argument.name] ?? "");
      return problem ? [[argument.name, problem]] : [];
    }),
  );
  const reversed = spanProblem(command, values);
  if (reversed && !problems.to) problems.to = reversed;
  return problems;
}

/**
 * What is wrong with a span's two times together, said under its `to` field: a span (DUMP's) must
 * not end before it starts. Null when the Command has no span or either time is still unreadable.
 */
export function spanProblem(
  command: Pick<LibraryCommand, "arguments">,
  values: FormValues,
): string | null {
  const isTime = (name: string) =>
    command.arguments.some((argument) => argument.name === name && argument.kind === "time");
  if (!isTime("from") || !isTime("to")) return null;
  const from = parseTimeText(values.from ?? "");
  const to = parseTimeText(values.to ?? "");
  return from !== null && to !== null && to < from ? "Enter a time after From" : null;
}

/** Whether sending `command` with `values` needs a second confirmation. */
export function isRisky(command: LibraryCommand, values: FormValues): boolean {
  const { risky } = command;
  if (risky.kind === "never") return false;
  if (risky.kind === "always") return true;
  return values[risky.argument] === risky.value;
}

/** What the confirmation dialog says: its title, its body, and its confirm button. */
export type Confirmation = { title: string; body: string; confirm: string };

/**
 * Whether the Operator is sending a Command now, holding it for the next pass, or storing it in
 * the Onboard Schedule to run later.
 */
export type Action = "send" | "queue" | "schedule";

type RiskyWords = Confirmation & { queue: string; schedule: string; effect: string };

// The app flow's words for each risky Command (S5), keyed by the Command and, for SET_MODE,
// ADCS_MODE and HEATER, the mode.
const CONFIRMATIONS: Record<string, RiskyWords> = {
  "SET_MODE SAFE": {
    title: "Switch BALKAN-2-SIM to safe mode?",
    body: "The platform draw drops to 6 W, Housekeeping comes down every 10 s and the Onboard Schedule stops. Only SET_MODE NOMINAL brings it back.",
    confirm: "Send SET_MODE SAFE",
    queue: "Queue SET_MODE SAFE",
    schedule: "Schedule SET_MODE SAFE",
    effect: "Safe mode: 6 W, Housekeeping every 10 s",
  },
  "ADCS_MODE DETUMBLE": {
    title: "Switch the ADCS to DETUMBLE?",
    body: "BALKAN-2-SIM stops pointing while its magnetorquers slow it down. Solar input falls until it is back in SUN.",
    confirm: "Send ADCS_MODE DETUMBLE",
    queue: "Queue ADCS_MODE DETUMBLE",
    schedule: "Schedule ADCS_MODE DETUMBLE",
    effect: "Stops pointing until it is back in SUN",
  },
  "HEATER OFF": {
    title: "Switch the battery heater off?",
    body: "Nothing keeps the battery warm in eclipse. Below 0 °C it can be damaged.",
    confirm: "Switch heater off",
    queue: "Queue heater off",
    schedule: "Schedule heater off",
    effect: "Nothing keeps the battery warm",
  },
  TX_OFF: {
    title: "Switch the transmitter off?",
    body: "No Telemetry comes down until TX ON runs. Commands still reach the spacecraft.",
    confirm: "Send TX OFF",
    queue: "Queue TX OFF",
    schedule: "Schedule TX OFF",
    effect: "No Telemetry until TX ON",
  },
  CLEAR_STORE: {
    title: "Clear the Onboard store?",
    body: "Every recorded packet not yet dumped is lost. This can't be undone.",
    confirm: "Clear Onboard store",
    queue: "Queue clearing the Onboard store",
    schedule: "Schedule clearing the Onboard store",
    effect: "Every recorded packet not yet dumped is lost",
  },
  SET_ONBOARD_TIME: {
    title: "Set onboard time?",
    body: "BALKAN-2-SIM's clock jumps to the Sim Clock. Onboard Schedule entries run by the corrected time.",
    confirm: "Set onboard time",
    queue: "Queue setting onboard time",
    schedule: "Schedule setting onboard time",
    effect: "The onboard clock jumps to the Sim Clock",
  },
  HK_OFF: {
    title: "Switch Housekeeping off?",
    body: "No Housekeeping comes down until it is switched on again. The Onboard store keeps recording.",
    confirm: "Switch Housekeeping off",
    queue: "Queue Housekeeping off",
    schedule: "Schedule Housekeeping off",
    effect: "No Housekeeping until it is switched on",
  },
};

/** The short line a risky Command gets in a list, as when releasing a queue. */
export function riskyName(command: LibraryCommand, values: FormValues): string {
  const byMode = ["SET_MODE", "ADCS_MODE", "HEATER"].includes(command.name);
  return byMode ? `${command.name} ${values.mode}` : command.name;
}

/**
 * The confirmation a risky Command needs before it is sent or queued; null for one that needs
 * none. The button names what it does: "Send TX OFF", "Queue TX OFF" or "Schedule TX OFF".
 */
export function confirmationFor(
  command: LibraryCommand,
  values: FormValues,
  action: Action = "send",
): Confirmation | null {
  if (!isRisky(command, values)) return null;
  const known = CONFIRMATIONS[riskyName(command, values)];
  if (!known) {
    const verb = { send: "Send", queue: "Queue", schedule: "Schedule" }[action];
    return {
      title: `${verb} ${command.name}?`,
      body: command.description,
      confirm: `${verb} ${command.name}`,
    };
  }
  return {
    title: known.title,
    body: known.body,
    confirm: { send: known.confirm, queue: known.queue, schedule: known.schedule }[action],
  };
}

/** What a risky Command will do, in a few words, for the list when releasing a queue. */
export function riskyEffect(command: LibraryCommand, values: FormValues): string {
  return CONFIRMATIONS[riskyName(command, values)]?.effect ?? command.description;
}

/** The problems shown, with `name`'s set to `problem`, or taken away when it is null. */
export function withProblem(
  shown: Readonly<Record<string, string>>,
  name: string,
  problem: string | null,
): Record<string, string> {
  const next = { ...shown };
  if (problem === null) delete next[name];
  else next[name] = problem;
  return next;
}

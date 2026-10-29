import type { CommandArgument, LibraryCommand } from "./commandingApi";

/** The Operator's entries in a Command's form, by argument name, as typed or chosen. */
export type FormValues = Readonly<Record<string, string>>;

/** An argument's label: its name in words, "Mode" for `mode`. */
export function argumentLabel(argument: CommandArgument): string {
  const words = argument.name.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The helper text under an argument's label: its unit and valid range. */
export function argumentHelp(argument: CommandArgument): string | null {
  if (argument.kind === "enumeration") return null;
  const unit = argument.unit ? ` ${argument.unit}` : "";
  return `${argument.min} to ${argument.max}${unit}`;
}

/** What is wrong with an argument's value, as the line under its field says it; null if nothing. */
export function argumentProblem(argument: CommandArgument, value: string): string | null {
  if (argument.kind === "enumeration") {
    return argument.choices.includes(value) ? null : `Enter a ${argumentLabel(argument)}`;
  }
  const number = Number(value.trim());
  const valid =
    value.trim() !== "" &&
    Number.isInteger(number) &&
    number >= argument.min &&
    number <= argument.max;
  const unit = argument.unit ? ` ${argument.unit}` : "";
  return valid ? null : `Enter a value from ${argument.min} to ${argument.max}${unit}`;
}

/** Every argument's problem, by name; empty when the Command can go. */
export function formProblems(command: LibraryCommand, values: FormValues): Record<string, string> {
  return Object.fromEntries(
    command.arguments.flatMap((argument) => {
      const problem = argumentProblem(argument, values[argument.name] ?? "");
      return problem ? [[argument.name, problem]] : [];
    }),
  );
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

// The app flow's words for each risky Command (S5), keyed by the Command and, for SET_MODE, its Mode.
const CONFIRMATIONS: Record<string, RiskyWords> = {
  "SET_MODE SAFE": {
    title: "Switch BALKAN-2-SIM to safe mode?",
    body: "The platform draw drops to 6 W, Housekeeping comes down every 10 s and the Onboard Schedule stops. Only SET_MODE NOMINAL brings it back.",
    confirm: "Send SET_MODE SAFE",
    queue: "Queue SET_MODE SAFE",
    schedule: "Schedule SET_MODE SAFE",
    effect: "Safe mode: 6 W, Housekeeping every 10 s",
  },
  TX_OFF: {
    title: "Switch the transmitter off?",
    body: "No Telemetry comes down until TX ON runs. Commands still reach the spacecraft.",
    confirm: "Send TX OFF",
    queue: "Queue TX OFF",
    schedule: "Schedule TX OFF",
    effect: "No Telemetry until TX ON",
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
  return command.name === "SET_MODE" ? `SET_MODE ${values.mode}` : command.name;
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

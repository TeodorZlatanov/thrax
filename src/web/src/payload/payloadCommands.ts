import { type CommandArgument, issueCommand, releaseCommand } from "../commanding/commandingApi";
import type { MissionAddresses } from "../mission/missionAddresses";

/** PAYLOAD_LIST: the Payload Store's file list, in parts. */
export const PAYLOAD_LIST = { qualifiedName: "/BALKAN2/PAYLOAD_LIST", arguments: [] };

/** PAYLOAD_DELETE: one Image, by its number. */
export const PAYLOAD_DELETE = {
  qualifiedName: "/BALKAN2/PAYLOAD_DELETE",
  arguments: [
    { name: "image_number", kind: "integer", min: 1, max: 999_999, unit: "" },
  ] satisfies CommandArgument[],
};

/** FS_DOWNLINK: one Image down over S-band, after any asked for before it. */
export const FS_DOWNLINK = {
  qualifiedName: "/BALKAN2/FS_DOWNLINK",
  arguments: PAYLOAD_DELETE.arguments,
};

/**
 * Send a payload Command now during contact, or leave it in the next-pass queue; resolves with
 * its id, and rejects with Yamcs's reason when Yamcs refuses it.
 */
export async function sendOrQueue(
  addresses: MissionAddresses,
  command: typeof PAYLOAD_LIST | typeof PAYLOAD_DELETE | typeof FS_DOWNLINK,
  values: Readonly<Record<string, string>>,
  sendNow: boolean,
): Promise<string> {
  const id = await issueCommand(addresses, command, values);
  if (sendNow) await releaseCommand(addresses, id, "accept");
  return id;
}

/** The Commands an Imaging Plan puts in the Onboard Schedule, by name, as the form takes them. */
export const PLAN_COMMANDS = {
  ADCS_TARGET: {
    qualifiedName: "/BALKAN2/ADCS_TARGET",
    arguments: [
      { name: "latitude", kind: "decimal", min: -90, max: 90, unit: "deg" },
      { name: "longitude", kind: "decimal", min: -180, max: 180, unit: "deg" },
    ] satisfies CommandArgument[],
  },
  IMG_CAPTURE: {
    qualifiedName: "/BALKAN2/IMG_CAPTURE",
    arguments: [
      { name: "bands", kind: "enumeration", choices: ["PAN", "ALL"] },
    ] satisfies CommandArgument[],
  },
  ADCS_MODE: {
    qualifiedName: "/BALKAN2/ADCS_MODE",
    arguments: [
      { name: "mode", kind: "enumeration", choices: ["DETUMBLE", "SUN", "NADIR"] },
    ] satisfies CommandArgument[],
  },
};

/**
 * Send a plan's Commands to the Onboard Schedule in order, each at its run time: now during
 * contact, or left in the next-pass queue. Resolves with their ids; rejects at the first refusal.
 */
export async function sendPlanCommands(
  addresses: MissionAddresses,
  commands: readonly {
    name: keyof typeof PLAN_COMMANDS;
    args: Record<string, string>;
    run_at: string;
  }[],
  sendNow: boolean,
): Promise<string[]> {
  const ids: string[] = [];
  for (const command of commands) {
    const id = await issueCommand(
      addresses,
      PLAN_COMMANDS[command.name],
      command.args,
      Date.parse(command.run_at),
    );
    if (sendNow) await releaseCommand(addresses, id, "accept");
    ids.push(id);
  }
  return ids;
}

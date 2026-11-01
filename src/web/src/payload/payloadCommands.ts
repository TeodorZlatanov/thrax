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

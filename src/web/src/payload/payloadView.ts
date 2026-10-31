import type { Image } from "./payloadApi";

/** "25 MB", "200 MB", "1.2 GB": sizes in decimal units, as the spacecraft model gives them. */
export function sizeText(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  return `${Math.round(bytes / 1e6)} MB`;
}

/** "31 Oct 14:02:07 UTC", to the second. */
export function capturedText(iso: string): string {
  const day = new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  return `${day} ${new Date(iso).toISOString().slice(11, 19)} UTC`;
}

/** "42.70° N 23.32° E", or "Off the Earth" when -Z missed it. */
export function footprintText(image: Image): string {
  if (image.latitude_deg === null || image.longitude_deg === null) return "Off the Earth";
  const latitude = `${Math.abs(image.latitude_deg).toFixed(2)}° ${image.latitude_deg < 0 ? "S" : "N"}`;
  const longitude = `${Math.abs(image.longitude_deg).toFixed(2)}° ${image.longitude_deg < 0 ? "W" : "E"}`;
  return `${latitude} ${longitude}`;
}

/** The state chip's words. */
export function stateText(image: Image): string {
  return image.state === "onboard" ? "Onboard" : "Deleted";
}

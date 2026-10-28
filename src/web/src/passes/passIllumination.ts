import type { LightIconName } from "../eclipses/LightIcon";
import type { PassSummary } from "./passesApi";
import { formatPassTime } from "./passTimes";

/** How a pass row names the light during its pass, with the icon that goes with it. */
export type PassIllumination = { icon: LightIconName; label: string };

/** Sunlit, eclipse, or the changes in order ("Sunlit → eclipse"), from AOS to LOS. */
export function passIllumination(pass: PassSummary): PassIllumination {
  const states = [pass.sunlit_at_aos, ...pass.illumination_changes.map((change) => change.sunlit)];
  const label = states
    .map((sunlit, index) => {
      const word = sunlit ? "sunlit" : "eclipse";
      return index === 0 ? word[0].toUpperCase() + word.slice(1) : word;
    })
    .join(" → ");
  if (states.length === 1) return { icon: pass.sunlit_at_aos ? "sun" : "moon", label };
  if (states.length === 2) return { icon: pass.sunlit_at_aos ? "sunset" : "sunrise", label };
  return { icon: "sun-moon", label };
}

/** Each change during the pass with its time: "Enters eclipse 14:36:02". */
export function passIlluminationChanges(pass: PassSummary): string[] {
  return pass.illumination_changes.map(
    (change) =>
      `${change.sunlit ? "Leaves" : "Enters"} eclipse ${formatPassTime(change.utc, Date.parse(pass.aos))}`,
  );
}

import { SPACECRAFT_COLOURS, type SpacecraftIdentity } from "./fleetApi";
import "./SpacecraftName.css";

/** A spacecraft's name after a dot in its colour: the colour never stands without the name. */
export function SpacecraftName({
  spacecraft,
}: {
  spacecraft: Pick<SpacecraftIdentity, "name" | "colour">;
}) {
  return (
    <span className="spacecraft-name">
      <span
        className="spacecraft-dot"
        style={{ background: SPACECRAFT_COLOURS[spacecraft.colour] }}
        aria-hidden="true"
      />
      {spacecraft.name}
    </span>
  );
}

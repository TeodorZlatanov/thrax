import { Select } from "../controls/Select";
import { EVERY, type SpacecraftFilterState } from "./useSpacecraftFilter";

/** The spacecraft picker; with one spacecraft there is nothing to pick, so it isn't shown. */
export function SpacecraftFilter({ filter }: { filter: SpacecraftFilterState }) {
  if (filter.missions.length < 2) return null;
  return (
    <div className="spacecraft-filter">
      <Select
        label="Spacecraft"
        value={filter.chosen}
        options={[
          { value: EVERY, label: "Every spacecraft" },
          ...filter.missions.map((each) => ({
            value: each.mission,
            label: each.spacecraft.name,
          })),
        ]}
        onChange={filter.choose}
      />
    </div>
  );
}

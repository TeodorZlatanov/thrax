/** The id of a station's card on the Ground Stations screen. */
export function stationCardId(stationId: string): string {
  return `ground-station-${stationId}`;
}

/** Scroll to a station's card on the Ground Stations screen and move focus to it; false if not shown yet. */
export function showStationCard(stationId: string): boolean {
  const card = document.getElementById(stationCardId(stationId));
  if (!card) return false;
  card.scrollIntoView({ block: "center" });
  card.focus({ preventScroll: true });
  return true;
}

/** The element the pill moves focus to: the panel's pass card, or the panel when it has none. */
export const PASS_CARD_ID = "pass-panel-card";
export const PASS_PANEL_ID = "pass-panel";

/** Scroll to the pass card on Orbit Tracking and move focus to it. */
export function showPassCard() {
  const target = document.getElementById(PASS_CARD_ID) ?? document.getElementById(PASS_PANEL_ID);
  target?.scrollIntoView({ block: "nearest" });
  target?.focus();
}

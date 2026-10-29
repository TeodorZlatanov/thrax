import { PARAMETERS } from "./parameters";

const STORAGE_KEY = "thrax.telemetry.plotParameter";

/** The parameter the plot shows until the Operator chooses another. */
export const DEFAULT_PLOT_PARAMETER = "BAT_SOC";

/**
 * The plotted parameter saved on this browser. An unreadable value, or a name that isn't a
 * Telemetry parameter any more, falls back to State of charge.
 */
export function readPlotParameter(): string {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored !== null && PARAMETERS.some((parameter) => parameter.name === stored)) return stored;
  } catch {
    // Storage can be blocked; the default applies then.
  }
  return DEFAULT_PLOT_PARAMETER;
}

/** Remember the plotted parameter for the next visit; a storage failure only loses the memory. */
export function savePlotParameter(name: string): void {
  try {
    localStorage.setItem(STORAGE_KEY, name);
  } catch {
    // Not remembering is harmless; the choice still applies for this visit.
  }
}

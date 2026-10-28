import { formatSimClock } from "../clock/formatSimClock";
import { parseEclipses } from "../eclipses/eclipsesApi";
import { useSimClock } from "../clock/useSimClock";
import { OrbitTracking } from "../orbit/OrbitTracking";
import { PassNotices } from "../passes/PassNotices";
import { passStatus } from "../passes/passStatus";
import { parsePasses } from "../passes/passesApi";
import { PassStatusPill } from "../passes/PassStatusPill";
import { useStations } from "../orbit/useStations";
import { isLost, usePoll } from "../polling/usePoll";
import { usePredictionPoll } from "../polling/usePredictionPoll";
import "./AppShell.css";

const HEALTH_POLL_MS = 2000;

function parseHealth(body: unknown): "ok" {
  if ((body as { status?: unknown } | null)?.status !== "ok") throw new Error("Not healthy");
  return "ok";
}

/** The full-screen notice for when no Thrax service answers; it holds focus until reloaded. */
function ServicesDownNotice() {
  return (
    <div
      className="services-down"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="services-down-text"
    >
      <div className="glass services-down-panel">
        <p id="services-down-text">
          Thrax services aren't running. Start them with <code>./manage.py up</code>, then reload.
        </p>
        {/* oxlint-disable-next-line jsx-a11y/no-autofocus -- a modal notice moves focus to its one action */}
        <button type="button" className="button" autoFocus onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    </div>
  );
}

/** The rail and top bar around every screen. */
export function AppShell() {
  const clock = useSimClock();
  const flightDynamicsHealth = usePoll("/api/fd/health", HEALTH_POLL_MS, parseHealth);
  const noServiceAnswers = clock.status === "lost" && isLost(flightDynamicsHealth);
  const passes = usePredictionPoll("/api/fd/passes", parsePasses);
  const eclipses = usePredictionPoll("/api/fd/eclipses", parseEclipses);
  // Pass and eclipse times count against the Sim Clock, or browser time while it is connecting or lost.
  const nowMs = clock.status === "connecting" ? passes.checkedAtMs : Date.parse(clock.reading.utc);
  const stationsLoad = useStations();
  const status = passStatus(passes.latest, isLost(passes), nowMs, stationsLoad.stations);

  return (
    <>
      <div className="shell" inert={noServiceAnswers}>
        <nav className="rail" aria-label="Screens">
          <div className="rail-logo" aria-label="THRAX">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinejoin="round"
            >
              <path d="M12 2 3.5 7v10L12 22l8.5-5V7z" />
              <path d="m3.5 7 8.5 5 8.5-5M12 12v10" />
            </svg>
          </div>
          <hr />
          <button className="rail-item active" aria-current="page" title="Orbit Tracking">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">
              <circle cx="12" cy="12" r="9" />
              <path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z" />
              <path d="M5 7.5c2 .8 4.4 1.2 7 1.2s5-.4 7-1.2M5 16.5c2-.8 4.4-1.2 7-1.2s5 .4 7 1.2" />
            </svg>
          </button>
        </nav>

        <main className="main">
          <OrbitTracking
            passes={passes}
            eclipses={eclipses}
            nowMs={nowMs}
            stationsLoad={stationsLoad}
          />
          <PassNotices answer={passes.latest} nowMs={nowMs} stations={stationsLoad.stations} />
          <header className="topbar">
            <div className="glass spacecraft">
              <b>BALKAN-2-SIM</b>
              <small>6U · NORAD 69024 (shadowed)</small>
            </div>
            <PassStatusPill status={status} />
            <div className={`glass clock ${clock.status}`} role="timer" aria-live="off">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
              >
                <circle cx="12" cy="12" r="9" />
                <path d="M12 7v5l3 2" />
              </svg>
              {clock.status === "connecting" ? (
                <b>Connecting to the Sim Clock</b>
              ) : (
                <>
                  <b className="mono">{formatSimClock(clock.reading)}</b>
                  <span className="muted">UTC</span>
                </>
              )}
              {clock.status === "live" && <span className="live">LIVE</span>}
              {clock.status === "lost" && (
                <span className="clock-lost">Clock feed lost, showing browser time</span>
              )}
              <span className="visually-hidden" role="status">
                {clock.status === "lost" ? "Clock feed lost, showing browser time" : ""}
              </span>
            </div>
          </header>
        </main>
      </div>
      {noServiceAnswers && <ServicesDownNotice />}
    </>
  );
}

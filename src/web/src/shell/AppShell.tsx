import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { formatSimClock, speedText } from "../clock/formatSimClock";
import { parseEclipses } from "../eclipses/eclipsesApi";
import { useSimClock } from "../clock/useSimClock";
import { OrbitTracking } from "../orbit/OrbitTracking";
import { AlarmCount } from "../alarms/AlarmCount";
import { AlarmStrip } from "../alarms/AlarmStrip";
import { Alarms, SirenIcon } from "../alarms/Alarms";
import { useAlarms } from "../alarms/useAlarms";
import { Anomalies, SearchCheckIcon } from "../anomalies/Anomalies";
import { Attitude } from "../attitude/Attitude";
import type { Opens } from "../debriefs/debriefsApi";
import { Debriefs, GraduationCapIcon } from "../debriefs/Debriefs";
import { ApertureIcon, Payload } from "../payload/Payload";
import { HistoryIcon, Replay } from "../replay/Replay";
import { Instructor } from "../instructor/Instructor";
import { isLive, type MissionAddresses, scenarioAddresses } from "../mission/missionAddresses";
import { type Arrival, flyingOf, useFleet } from "../mission/useFleet";
import { MissionAddressesProvider } from "../mission/MissionAddressesProvider";
import { useRunEnding } from "../mission/useRunEnding";
import { useScenarioRun } from "../mission/useScenarioRun";
import { Logbook, NotebookPenIcon } from "../logbook/Logbook";
import { ListChecksIcon, Procedures } from "../procedures/Procedures";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { MissionOverview } from "../overview/MissionOverview";
import { savePlotParameter } from "../telemetry/plotParameter";
import type { PlotRange } from "../telemetry/plotRange";
import { PassNotices } from "../passes/PassNotices";
import type { PassNotice } from "../passes/passStatus";
import { passStatus } from "../passes/passStatus";
import { parsePasses } from "../passes/passesApi";
import { showPassCard } from "../passes/passCard";
import { PassStatusPill } from "../passes/PassStatusPill";
import { parseContact } from "../telemetry/contactApi";
import { useStations } from "../orbit/useStations";
import { readRailExpanded, saveRailExpanded } from "./railPreference";
import { isLost, usePoll } from "../polling/usePoll";
import { usePredictionPoll } from "../polling/usePredictionPoll";
import { type AosNotice, aosNoticeText, nextAosNotice } from "../commanding/aosNotice";
import { Commanding } from "../commanding/Commanding";
import { OnboardSchedule } from "../schedule/OnboardSchedule";
import { NEXT_PASS_QUEUE } from "../commanding/commandingApi";
import { CONFLICTS_URL, parseConflicts } from "../stations/conflictsApi";
import { GroundStations } from "../stations/GroundStations";
import { PassScheduler } from "../passPlan/PassScheduler";
import { SatelliteIcon, SpacecraftScreen } from "../spacecraft/SpacecraftScreen";
import { servingOther } from "../stations/servingOther";
import { CpuIcon, Subsystems } from "../subsystems/Subsystems";
import { Telemetry } from "../telemetry/Telemetry";
import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import "./AppShell.css";
import { Accounts } from "../accounts/Accounts";
import { YourAccount } from "../accounts/YourAccount";
import { AccountMenu } from "../session/AccountMenu";
import { InstructorsOnly } from "../session/InstructorsOnly";
import { useActsAs } from "../session/roles";
import { useSession } from "../session/useSession";
import { MissionMenu } from "./MissionMenu";
import { ScenarioBanner } from "./ScenarioBanner";
import { SCREEN_PATHS, type Screen, useScreen } from "./screens";
import { ThraxMark } from "./ThraxMark";

const HEALTH_POLL_MS = 2000;
// Once a second, for live link values during a pass; it also gives each Station status.
const CONTACT_POLL_MS = 1000;
// They move only with an element set or a choice, which asks again at once.
const CONFLICTS_POLL_MS = 15_000;

function parseHealth(body: unknown): "ok" {
  if ((body as { status?: unknown } | null)?.status !== "ok") throw new Error("Not healthy");
  return "ok";
}

/**
 * Starts the page at its top. Keyed by the screen, so each one opens there. It comes before the
 * screen, whose own effects may then scroll on to a card it was opened for.
 */
function PageTop() {
  const mark = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const page = mark.current?.closest("main");
    if (page) page.scrollTop = 0;
  }, []);
  return <span ref={mark} hidden />;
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
      <div className="surface services-down-panel">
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

const RAIL: { screen: Screen; name: string; icon: React.ReactNode }[] = [
  {
    screen: "mission-overview",
    name: "Mission Overview",
    // Lucide layout-grid, as the design brief gives it.
    icon: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1" />
        <rect x="14" y="3" width="7" height="7" rx="1" />
        <rect x="14" y="14" width="7" height="7" rx="1" />
        <rect x="3" y="14" width="7" height="7" rx="1" />
      </>
    ),
  },
  {
    screen: "orbit-tracking",
    name: "Orbit Tracking",
    icon: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M3 12h18M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3Z" />
        <path d="M5 7.5c2 .8 4.4 1.2 7 1.2s5-.4 7-1.2M5 16.5c2-.8 4.4-1.2 7-1.2s5 .4 7 1.2" />
      </>
    ),
  },
  {
    screen: "attitude",
    name: "Attitude",
    // Lucide rotate-3d.
    icon: (
      <>
        <path d="M16.466 7.5C15.643 4.237 13.952 2 12 2 9.239 2 7 6.477 7 12s2.239 10 5 10c.342 0 .677-.069 1-.2" />
        <path d="m15.194 13.707 3.814 1.86-1.86 3.814" />
        <path d="M19 15.57c-1.804.885-4.274 1.43-7 1.43-5.523 0-10-2.239-10-5s4.477-5 10-5c4.838 0 8.873 1.718 9.8 4" />
      </>
    ),
  },
  {
    screen: "telemetry",
    name: "Telemetry",
    // The mock's gauge icon.
    icon: (
      <>
        <path d="M4.5 17a8.5 8.5 0 1 1 15 0" />
        <path d="m12 13 3.5-4.5" />
        <circle cx="12" cy="13" r="1.2" />
      </>
    ),
  },
  {
    screen: "subsystems",
    name: "Subsystems",
    icon: <CpuIcon />,
  },
  {
    screen: "ground-stations",
    name: "Ground Stations",
    // The mock's dish icon.
    icon: (
      <>
        <path d="M4 10a7.3 7.3 0 0 0 10 10Z" />
        <path d="m9 15 3-3" />
        <path d="M17 13a6 6 0 0 0-6-6" />
        <path d="M21 13A10 10 0 0 0 11 3" />
      </>
    ),
  },
  {
    screen: "pass-scheduler",
    name: "Pass Scheduler",
    // Lucide calendar-range.
    icon: (
      <>
        <rect width="18" height="18" x="3" y="4" rx="2" />
        <path d="M16 2v4M3 10h18M8 2v4M17 14h-6M13 18H7M7 14h.01M17 18h.01" />
      </>
    ),
  },
  {
    screen: "commanding",
    name: "Commanding",
    // The mock's command-key icon.
    icon: <path d="M15 6v12a3 3 0 1 0 3-3H6a3 3 0 1 0 3 3V6a3 3 0 1 0-3 3h12a3 3 0 1 0-3-3" />,
  },
  {
    screen: "onboard-schedule",
    name: "Onboard Schedule",
    // Lucide calendar-clock: the mock has no icon for it.
    icon: (
      <>
        <path d="M21 7.5V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.5" />
        <path d="M16 2v4" />
        <path d="M8 2v4" />
        <path d="M3 10h5" />
        <path d="M17.5 17.5 16 16.3V14" />
        <circle cx="16" cy="16" r="6" />
      </>
    ),
  },
  {
    screen: "procedures",
    name: "Procedures",
    icon: <ListChecksIcon />,
  },
  {
    screen: "alarms",
    name: "Alarms",
    icon: <SirenIcon />,
  },
  {
    screen: "logbook",
    name: "Logbook",
    icon: <NotebookPenIcon />,
  },
  {
    screen: "anomalies",
    name: "Anomalies",
    icon: <SearchCheckIcon />,
  },
  {
    screen: "debriefs",
    name: "Debriefs",
    icon: <GraduationCapIcon />,
  },
  {
    screen: "payload",
    name: "Payload",
    icon: <ApertureIcon />,
  },
  {
    screen: "replay",
    name: "Replay",
    icon: <HistoryIcon />,
  },
  {
    screen: "spacecraft",
    name: "Spacecraft",
    icon: <SatelliteIcon />,
  },
];

/** The rail and top bar around every screen. */
export function AppShell() {
  const scenarioRun = useScenarioRun();
  const [screen, openScreen] = useScreen();
  // The pill opens Orbit Tracking first when it's clicked on another screen.
  const passCardWanted = useRef(false);
  useEffect(() => {
    if (passCardWanted.current && screen === "orbit-tracking") {
      passCardWanted.current = false;
      showPassCard();
    }
  }, [screen]);
  const addresses = useMissionAddresses();
  const fleet = useFleet();
  // Read once: the screens open on it, and a later remount starts as usual.
  const [arrival] = useState<Arrival | null>(fleet.arrival);
  const { arrived } = fleet;
  useEffect(() => arrived(), [arrived]);
  const clock = useSimClock();
  const flightDynamicsHealth = usePoll(
    `${addresses.flightDynamics}/health`,
    HEALTH_POLL_MS,
    parseHealth,
  );
  const { account, onlyAccountsDown, actAs } = useSession();
  const isInstructor = useActsAs("instructor");
  // The Instructor's screen closes with the role, whether given up here or taken away.
  const wasInstructor = useRef(isInstructor);
  useEffect(() => {
    if (wasInstructor.current && !isInstructor && screen === "instructor") {
      openScreen("mission-overview");
    }
    wasInstructor.current = isInstructor;
  }, [isInstructor, screen, openScreen]);
  // So does the Accounts screen, with the permission to manage them.
  const managesAccounts = account?.managesAccounts ?? false;
  const wasManager = useRef(managesAccounts);
  useEffect(() => {
    if (wasManager.current && !managesAccounts && screen === "accounts") {
      openScreen("mission-overview");
    }
    wasManager.current = managesAccounts;
  }, [managesAccounts, screen, openScreen]);
  const noServiceAnswers =
    clock.status === "lost" && isLost(flightDynamicsHealth) && !onlyAccountsDown;
  const passes = usePredictionPoll(`${addresses.flightDynamics}/passes`, parsePasses);
  const eclipses = usePredictionPoll(`${addresses.flightDynamics}/eclipses`, parseEclipses);
  const pastEclipses = usePredictionPoll(
    `${addresses.flightDynamics}/eclipses/last-24-hours`,
    parseEclipses,
  );
  // Pass and eclipse times count against the Sim Clock, or browser time while it is connecting or lost.
  const nowMs = clock.status === "connecting" ? passes.checkedAtMs : Date.parse(clock.reading.utc);
  const stationsLoad = useStations();
  // One `/contact` poll for every screen: the globe, the pill and the station cards all show
  // Station status, and Offline must reach them all at the same moment.
  const contact = usePoll(`${addresses.stations}/contact`, CONTACT_POLL_MS, parseContact);
  const emulatorLost = isLost(contact);
  // Keyed by text, so the screens redraw when a station changes hands, not every second.
  const servingText = JSON.stringify(
    servingOther(passes.latest, contact.latest, fleet.spacecraft, addresses.spacecraft, nowMs),
  );
  const greying = useMemo(
    () => ({
      emulatorLost,
      servingOther: new Map(JSON.parse(servingText) as [string, string][]),
    }),
    [emulatorLost, servingText],
  );
  const [choices, setChoices] = useState(0);
  const shared = scenarioRun === null && flyingOf(fleet).length > 1;
  const conflicts = usePoll(shared ? CONFLICTS_URL : null, CONFLICTS_POLL_MS, parseConflicts, {
    refreshKey: String(choices),
  });
  const [conflictWanted, setConflictWanted] = useState<string | null>(null);
  const conflictShown = useCallback(() => setConflictWanted(null), []);
  const openConflict = useCallback(
    (conflictId: string) => {
      setConflictWanted(conflictId);
      openScreen("ground-stations");
    },
    [openScreen],
  );
  const status = passStatus(passes.latest, isLost(passes), nowMs, stationsLoad.stations, greying);
  // A station card asked for across screens: S4's card from Orbit Tracking, or the globe's from S4.
  const [groundStationsCardWanted, setGroundStationsCardWanted] = useState<string | null>(null);
  const [globeStationWanted, setGlobeStationWanted] = useState<string | null>(null);
  const [imageWanted, setImageWanted] = useState<number | null>(null);
  const [railExpanded, setRailExpanded] = useState(readRailExpanded);
  const [primeNotice, setPrimeNotice] = useState<PassNotice | null>(null);
  // The day the Logbook was asked to open on, from S8's event log; null is today.
  const [logbookDayWanted, setLogbookDayWanted] = useState<string | null>(null);
  // The spacecraft whose entries the Logbook was asked to open on, from S17; null is every one's.
  const [logbookMissionWanted, setLogbookMissionWanted] = useState<string | null>(null);
  // The run whose record S10 was asked to open on, from a Logbook entry; null is the active run.
  const [procedureRunWanted, setProcedureRunWanted] = useState<number | null>(
    arrival?.procedureRun ?? null,
  );
  // The Anomaly S12 was asked to open on, from a Logbook entry or Open Anomaly; null is the newest.
  const [anomalyWanted, setAnomalyWanted] = useState<number | null>(null);
  const [debriefWanted, setDebriefWanted] = useState<number | null>(null);
  const openDebrief = useCallback(
    (runId: number) => {
      setDebriefWanted(runId);
      openScreen("debriefs");
    },
    [openScreen],
  );
  useRunEnding(openDebrief);
  // A past run whose records S10, S11 and S12 show, opened from its debrief's timeline.
  const [pastRun, setPastRun] = useState<number | null>(null);
  const openRunRecord = useCallback(
    (runId: number, opens: Opens) => {
      setPastRun(runId);
      if (opens.kind === "anomaly") {
        setAnomalyWanted(Number(opens.id));
        openScreen("anomalies");
      } else if (opens.kind === "run") {
        setProcedureRunWanted(Number(opens.id));
        openScreen("procedures");
      } else {
        setLogbookDayWanted(opens.id.split("/")[0]);
        openScreen("logbook");
      }
    },
    [openScreen],
  );
  const pastAddresses = pastRun === null ? null : scenarioAddresses(pastRun);
  const inPastRun = (screenNode: React.ReactNode) =>
    pastAddresses ? (
      <MissionAddressesProvider addresses={pastAddresses}>{screenNode}</MissionAddressesProvider>
    ) : (
      screenNode
    );
  // The handover S11 was asked to open, from S8's handover card; null opens none.
  const [handoverWanted, setHandoverWanted] = useState<number | null>(null);
  // The range S3 was asked to plot, from a saved Telemetry view; null is the last 24 hours.
  const [plotRangeWanted, setPlotRangeWanted] = useState<PlotRange | null>(
    arrival?.plotRange ?? null,
  );
  const activeAlarms = useAlarms();
  const heldQueue = useYamcsRecord(NEXT_PASS_QUEUE);
  const uplinkStation = emulatorLost ? null : (contact.latest?.uplink_station ?? null);
  const held = heldQueue.lost ? null : (heldQueue.latest?.length ?? null);
  // Adjusting state during render as the inputs change, as React documents for this case.
  const [noticeInputs, setNoticeInputs] = useState<{ uplink: string | null; held: number | null }>({
    uplink: null,
    held: null,
  });
  const [aosNotice, setAosNotice] = useState<AosNotice | null>(null);
  if (noticeInputs.uplink !== uplinkStation || noticeInputs.held !== held) {
    setNoticeInputs({ uplink: uplinkStation, held });
    setAosNotice(nextAosNotice(aosNotice, noticeInputs.uplink, uplinkStation, held));
  }
  const [queueFocusWanted, setQueueFocusWanted] = useState(false);
  // The Command whose row Commanding was asked to open, from the Attitude screen's Pass line.
  const [commandWanted, setCommandWanted] = useState<string | null>(null);
  const commandShown = useCallback(() => setCommandWanted(null), []);
  const queueFocused = useCallback(() => setQueueFocusWanted(false), []);
  const openGroundStationsCard = useCallback(
    (stationId: string) => {
      setGroundStationsCardWanted(stationId);
      openScreen("ground-stations");
    },
    [openScreen],
  );
  const showStationOnGlobe = useCallback(
    (stationId: string) => {
      setGlobeStationWanted(stationId);
      openScreen("orbit-tracking");
    },
    [openScreen],
  );
  // S3 opens on a parameter over the last 24 hours, or over a saved Telemetry view's range.
  const openTelemetry = useCallback(
    (parameter: string, range: PlotRange | null = null) => {
      savePlotParameter(parameter);
      setPlotRangeWanted(range);
      openScreen("telemetry");
    },
    [openScreen],
  );
  /**
   * Open a screen that shows one spacecraft on the one `owner` is, making it active first.
   * `here` opens it when that is the Active spacecraft already, or in a past run's records.
   */
  const openOn = useCallback(
    (
      owner: Pick<MissionAddresses, "spacecraft" | "mission">,
      to: Screen,
      here: () => void,
      opensOn: Arrival = {},
    ) => {
      const { noradId } = owner.spacecraft;
      if (!isLive({ ...addresses, ...owner }) || noradId === addresses.spacecraft.noradId) {
        here();
        return;
      }
      openScreen(to);
      fleet.activate(noradId, opensOn);
    },
    [addresses, fleet, openScreen],
  );
  const openTelemetryOf = useCallback(
    (
      parameter: string,
      owner: Pick<MissionAddresses, "spacecraft" | "mission">,
      range: PlotRange | null = null,
    ) => {
      savePlotParameter(parameter);
      openOn(owner, "telemetry", () => openTelemetry(parameter, range), { plotRange: range });
    },
    [openOn, openTelemetry],
  );
  // S12 opens on an Anomaly just opened from S9 or S11.
  const openAnomalyScreen = useCallback(
    (number: number) => {
      setAnomalyWanted(number);
      openScreen("anomalies");
    },
    [openScreen],
  );
  const groundStationsCardShown = useCallback(() => setGroundStationsCardWanted(null), []);
  const globeStationShown = useCallback(() => setGlobeStationWanted(null), []);
  const imageShown = useCallback(() => setImageWanted(null), []);
  const openPassCard = useCallback(() => {
    if (screen === "orbit-tracking") showPassCard();
    else {
      passCardWanted.current = true;
      openScreen("orbit-tracking");
    }
  }, [screen, openScreen]);
  const announcePrimeChange = useCallback(
    (text: string) => setPrimeNotice({ id: `prime-${Date.now()}`, kind: "prime", text }),
    [],
  );

  return (
    <>
      <div
        className={["shell", scenarioRun ? "in-scenario" : "", railExpanded ? "rail-expanded" : ""]
          .filter(Boolean)
          .join(" ")}
        inert={noServiceAnswers}
      >
        <div className="rail-slot">
          <div className="rail">
            <div className="rail-head">
              <div className="rail-logo" aria-label="THRAX">
                <ThraxMark />
              </div>
              <span className="rail-wordmark" aria-hidden="true">
                THRAX
              </span>
              <button
                type="button"
                className="rail-toggle"
                aria-label={railExpanded ? "Collapse the rail" : "Expand the rail"}
                title={railExpanded ? "Collapse the rail" : "Expand the rail"}
                onClick={() => {
                  saveRailExpanded(!railExpanded);
                  setRailExpanded(!railExpanded);
                }}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  {/* Lucide chevrons-left and chevrons-right. */}
                  {railExpanded ? (
                    <path d="m11 17-5-5 5-5M18 17l-5-5 5-5" />
                  ) : (
                    <path d="m6 17 5-5-5-5M13 17l5-5-5-5" />
                  )}
                </svg>
              </button>
            </div>
            <hr />
            <nav className="rail-screens" aria-label="Screens">
              {RAIL.map((entry) => (
                <a
                  key={entry.screen}
                  href={SCREEN_PATHS[entry.screen]}
                  className={entry.screen === screen ? "rail-item active" : "rail-item"}
                  aria-current={entry.screen === screen ? "page" : undefined}
                  onClick={(event) => {
                    // A new tab or window opens as the browser does it; a plain click stays here.
                    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey)
                      return;
                    event.preventDefault();
                    // The rail opens the Logbook on today, whatever day an event log entry chose.
                    if (entry.screen === "logbook") {
                      setLogbookDayWanted(null);
                      setLogbookMissionWanted(null);
                      setHandoverWanted(null);
                    }
                    if (entry.screen === "procedures") setProcedureRunWanted(null);
                    if (entry.screen === "telemetry") setPlotRangeWanted(null);
                    if (entry.screen === "anomalies") setAnomalyWanted(null);
                    if (entry.screen === "debriefs") setDebriefWanted(null);
                    setPastRun(null);
                    openScreen(entry.screen);
                  }}
                >
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.7"
                    strokeLinecap="round"
                    aria-hidden="true"
                  >
                    {entry.icon}
                  </svg>
                  <span className="rail-label">{entry.name}</span>
                </a>
              ))}
            </nav>
            <AccountMenu
              onActing={(role) => role === "instructor" && openScreen("instructor")}
              onOpen={openScreen}
            />
          </div>
        </div>

        {scenarioRun && <ScenarioBanner run={scenarioRun} clock={clock} />}
        {/* The Alarms screen lists every alarm, so the strip would only repeat its first row. */}
        <div className="alarm-strip-slot" role="status" aria-live="polite">
          {screen !== "alarms" && (
            <AlarmStrip active={activeAlarms} onOpen={() => openScreen("alarms")} />
          )}
        </div>
        <main className={screen === "orbit-tracking" ? "main space" : "main"}>
          <PageTop key={screen} />
          {screen === "mission-overview" && (
            <MissionOverview
              passes={passes}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
              pastEclipses={pastEclipses.latest}
              alarms={activeAlarms}
              greying={greying}
              onOpenNextPass={openPassCard}
              onOpenStation={openGroundStationsCard}
              onOpenLogbook={(day) => {
                setLogbookMissionWanted(null);
                setLogbookDayWanted(day);
                openScreen("logbook");
              }}
              onReadHandover={(id) => {
                setLogbookMissionWanted(null);
                setLogbookDayWanted(null);
                setHandoverWanted(id);
                openScreen("logbook");
              }}
              onOpen={(target) => {
                if (target.screen === "telemetry" && target.plot) openTelemetry(target.plot);
                else openScreen(target.screen);
              }}
            />
          )}
          {screen === "orbit-tracking" && (
            <OrbitTracking
              passes={passes}
              eclipses={eclipses}
              contact={contact}
              nowMs={nowMs}
              stationsLoad={stationsLoad}
              stationToShow={globeStationWanted}
              onStationShown={globeStationShown}
              imageToShow={imageWanted}
              onImageShown={imageShown}
              onOpenGroundStations={openGroundStationsCard}
              greying={greying}
              conflicts={conflicts.latest ?? []}
              onOpenConflict={openConflict}
            />
          )}
          {screen === "attitude" && (
            <Attitude
              key={addresses.mission}
              passes={passes}
              stations={stationsLoad.stations}
              contact={contact}
              eclipses={[eclipses.latest, pastEclipses.latest]}
              greying={greying}
              nowMs={nowMs}
              onOpenCommand={(id) => {
                setCommandWanted(id);
                openScreen("commanding");
              }}
              onOpenCommanding={() => openScreen("commanding")}
            />
          )}
          {screen === "telemetry" && (
            <Telemetry
              key={plotRangeWanted ? `${plotRangeWanted.startMs}-${plotRangeWanted.endMs}` : "live"}
              initialRange={plotRangeWanted}
              passes={passes.latest}
              pastEclipses={pastEclipses.latest}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
              onOpenCommanding={() => openScreen("commanding")}
            />
          )}
          {screen === "subsystems" && (
            <Subsystems
              passes={passes.latest}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
              onOpen={(target) => openScreen(target.screen)}
            />
          )}
          {screen === "ground-stations" && (
            <GroundStations
              passes={passes}
              stationsLoad={stationsLoad}
              contact={contact}
              nowMs={nowMs}
              focusStationId={groundStationsCardWanted}
              onStationFocused={groundStationsCardShown}
              onShowOnGlobe={showStationOnGlobe}
              onPrimeChange={announcePrimeChange}
              greying={greying}
              conflicts={conflicts}
              conflictWanted={conflictWanted}
              onPlanAll={() => openScreen("pass-scheduler")}
              onConflictShown={conflictShown}
              onConflictChosen={() => setChoices((count) => count + 1)}
            />
          )}
          {screen === "pass-scheduler" && (
            <PassScheduler
              stations={stationsLoad.stations}
              onApproved={() => setChoices((count) => count + 1)}
            />
          )}
          {screen === "commanding" && (
            <Commanding
              passes={passes.latest}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
              focusQueue={queueFocusWanted}
              onQueueFocused={queueFocused}
              commandToShow={commandWanted}
              onCommandShown={commandShown}
            />
          )}
          {screen === "logbook" &&
            inPastRun(
              <Logbook
                key={`${logbookDayWanted ?? "today"}:${handoverWanted ?? "none"}:${logbookMissionWanted}`}
                nowMs={nowMs}
                initialDay={logbookDayWanted}
                onOpen={(target, owner) => {
                  if (target.screen === "ground-stations") openGroundStationsCard(target.stationId);
                  else if (target.screen === "procedures") {
                    const { runId } = target;
                    openOn(
                      owner,
                      "procedures",
                      () => {
                        setProcedureRunWanted(runId);
                        openScreen("procedures");
                      },
                      { procedureRun: runId },
                    );
                  } else if (target.screen === "anomalies") {
                    setAnomalyWanted(target.number);
                    openScreen("anomalies");
                  } else if (target.screen === "telemetry") openTelemetryOf(target.plot, owner);
                  else if (target.screen === "commanding") {
                    openOn(owner, "commanding", () => openScreen("commanding"));
                  } else openScreen(target.screen);
                }}
                onOpenAnomaly={openAnomalyScreen}
                alarms={activeAlarms}
                initialMission={logbookMissionWanted}
                initialHandover={handoverWanted}
              />,
            )}
          {screen === "alarms" && (
            <Alarms
              active={activeAlarms}
              passes={passes.latest}
              nowMs={nowMs}
              onOpenParameter={(parameter, spacecraft) =>
                openTelemetryOf(parameter, { spacecraft, mission: addresses.mission })
              }
              onOpenAnomaly={openAnomalyScreen}
            />
          )}
          {screen === "anomalies" &&
            inPastRun(
              <Anomalies
                key={anomalyWanted ?? "newest"}
                nowMs={nowMs}
                initialNumber={anomalyWanted}
                openAlarms={activeAlarms.alarms ?? []}
                onOpenTelemetry={(parameter, range, owner) =>
                  openTelemetryOf(parameter, owner, range)
                }
                onOpenLink={(opens, owner) => {
                  if (opens.screen === "logbook") {
                    setLogbookDayWanted(opens.day);
                    setLogbookMissionWanted(null);
                  }
                  if (opens.screen !== "procedures") {
                    openScreen(opens.screen);
                    return;
                  }
                  const { runId } = opens;
                  openOn(
                    owner,
                    "procedures",
                    () => {
                      setProcedureRunWanted(runId);
                      openScreen("procedures");
                    },
                    { procedureRun: runId },
                  );
                }}
              />,
            )}
          {screen === "instructor" &&
            (isInstructor ? (
              <Instructor onEnded={openDebrief} />
            ) : (
              <InstructorsOnly onLeave={() => openScreen("mission-overview")} />
            ))}
          {screen === "accounts" && (
            <Accounts
              onLeave={() => openScreen("mission-overview")}
              onOpenYours={() => openScreen("your-account")}
            />
          )}
          {screen === "your-account" && <YourAccount />}
          {screen === "debriefs" && (
            <Debriefs
              key={debriefWanted ?? "newest"}
              initialRunId={debriefWanted}
              onOpen={openRunRecord}
            />
          )}
          {screen === "replay" && <Replay />}
          {screen === "spacecraft" && (
            <SpacecraftScreen
              alarms={activeAlarms}
              nowMs={nowMs}
              stations={stationsLoad.stations}
              onOpenLogbook={(mission) => {
                setLogbookDayWanted(null);
                setHandoverWanted(null);
                setLogbookMissionWanted(mission);
                openScreen("logbook");
              }}
              onOpenOverview={() => openScreen("mission-overview")}
            />
          )}
          {screen === "payload" && (
            <Payload
              passes={passes.latest}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
              onOpenImage={(image) => {
                setImageWanted(image.number);
                openScreen("orbit-tracking");
              }}
            />
          )}
          {screen === "procedures" &&
            inPastRun(
              <Procedures
                key={procedureRunWanted ?? "active"}
                initialRunId={procedureRunWanted}
                passes={passes.latest}
                stations={stationsLoad.stations}
                contact={contact}
                nowMs={nowMs}
              />,
            )}
          {screen === "onboard-schedule" && (
            <OnboardSchedule
              passes={passes.latest}
              stations={stationsLoad.stations}
              contact={contact}
              nowMs={nowMs}
            />
          )}
          <header className="topbar">
            <MissionMenu
              alarms={activeAlarms}
              justSwitched={arrival !== null}
              onInstructor={() => {
                if (account?.roles.includes("instructor")) void actAs("instructor");
                openScreen("instructor");
              }}
              onManage={() => openScreen("spacecraft")}
            />
            <PassStatusPill status={status} onShow={openPassCard} />
            <AlarmCount active={activeAlarms} onOpen={() => openScreen("alarms")} />
            <div className={`surface clock ${clock.status}`} role="timer" aria-live="off">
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
              {clock.status === "live" &&
                (clock.reading.mode === "scenario" ? (
                  <span className="scenario-speed">{speedText(clock.reading)}</span>
                ) : (
                  <span className="live-tag">LIVE</span>
                ))}
              {clock.status === "lost" && (
                <span className="clock-lost">Clock feed lost, showing browser time</span>
              )}
              <span className="visually-hidden" role="status">
                {clock.status === "lost" ? "Clock feed lost, showing browser time" : ""}
              </span>
            </div>
          </header>
        </main>
        <PassNotices
          answer={passes.latest}
          nowMs={nowMs}
          stations={stationsLoad.stations}
          primeNotice={primeNotice}
          greying={greying}
        >
          {aosNotice && (
            <div className="pass-notice lasting">
              <span className="status-dot info" aria-hidden="true" />
              {aosNoticeText(
                aosNotice,
                stationsLoad.stations.find((station) => station.id === aosNotice.stationId)?.name ??
                  aosNotice.stationId,
              )}
              <a
                className="text-link"
                href="/commanding"
                onClick={(event) => {
                  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) {
                    return;
                  }
                  event.preventDefault();
                  setQueueFocusWanted(true);
                  openScreen("commanding");
                }}
              >
                Open Commanding
              </a>
              <button
                type="button"
                className="notice-close"
                aria-label="Dismiss"
                onClick={() => setAosNotice(null)}
              >
                ×
              </button>
            </div>
          )}
        </PassNotices>
      </div>
      {noServiceAnswers && <ServicesDownNotice />}
    </>
  );
}

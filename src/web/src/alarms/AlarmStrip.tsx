import { useState } from "react";

import { MissionAddressesProvider } from "../mission/MissionAddressesProvider";
import { SpacecraftName } from "../mission/SpacecraftName";
import { isLive } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { AcknowledgeForm } from "./AcknowledgeForm";
import { alarmKey, alarmNotice } from "./alarmsView";
import { noticeClosed, readNoticeClosedThrough, saveNoticeClosedThrough } from "./noticeDismissal";
import { type ActiveAlarms, spacecraftOfAlarm } from "./useAlarms";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

/**
 * The newest unacknowledged alarm, in a strip across the top that moves the screen down instead of
 * covering it. It never dismisses itself and makes no sound; while Yamcs is silent it keeps the
 * last alarm, greyed. The Operator can close it: it stays closed, on every screen and after a
 * reload, until a newer alarm arrives. The count in the top bar and S9 still show every alarm
 * waiting.
 */
export function AlarmStrip({ active, onOpen }: { active: ActiveAlarms; onOpen: () => void }) {
  const addresses = useMissionAddresses();
  // The shift closes one notice for the whole fleet, whichever spacecraft is active.
  const mission = isLive(addresses) ? "live" : addresses.mission;
  const notice = active.alarms && alarmNotice(active.alarms);
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [closedThroughMs, setClosedThroughMs] = useState(() => readNoticeClosedThrough(mission));
  if (!notice || noticeClosed(notice.alarm, closedThroughMs)) return null;
  const key = alarmKey(notice.alarm);
  const tone = notice.alarm.level === "ALARM" ? "alarm" : "warning";
  const raisedBy = active.missions.find((each) => each.mission === notice.alarm.mission);
  const spacecraft = spacecraftOfAlarm(active.missions, notice.alarm);
  const lost = active.unheard.has(notice.alarm.mission);

  return (
    <div className={`alarm-strip ${tone}${lost ? " greyed" : ""}`}>
      <span className={`chip ${tone}`}>{notice.alarm.level}</span>
      {spacecraft && <SpacecraftName spacecraft={spacecraft} />}
      <span className="alarm-strip-subject" title={notice.subject}>
        {notice.subject}
      </span>
      {notice.reading && <span className="alarm-strip-reading">{notice.reading}</span>}
      {notice.dumped && <span className="alarm-strip-note">{notice.dumped}</span>}
      {notice.more > 0 && <span className="alarm-strip-note">+{notice.more} more</span>}
      <div className="alarm-strip-actions">
        <RoleReason role="operator" />
        {acknowledging === key ? (
          <MissionAddressesProvider addresses={raisedBy ?? addresses}>
            <OnlyFor role="operator">
              <AcknowledgeForm
                alarm={notice.alarm}
                disabled={lost}
                onAcknowledged={() => setAcknowledging(null)}
                onCancel={() => setAcknowledging(null)}
              />
            </OnlyFor>
          </MissionAddressesProvider>
        ) : (
          <>
            <OnlyFor role="operator">
              <button
                type="button"
                className="button small"
                disabled={lost}
                onClick={() => setAcknowledging(key)}
              >
                Acknowledge
              </button>
            </OnlyFor>
            <a
              className="text-link"
              href="/alarms"
              onClick={(event) => {
                if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
                event.preventDefault();
                onOpen();
              }}
            >
              Open Alarms
            </a>
          </>
        )}
        <button
          type="button"
          className="notice-close"
          aria-label="Close the alarm notice"
          title="Close until a newer alarm"
          onClick={() => {
            const receivedMs = Date.parse(notice.alarm.receivedAt);
            saveNoticeClosedThrough(mission, receivedMs);
            setClosedThroughMs(receivedMs);
          }}
        >
          ×
        </button>
      </div>
    </div>
  );
}

import { useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { AcknowledgeForm } from "./AcknowledgeForm";
import { alarmKey, alarmNotice } from "./alarmsView";
import { noticeClosed, readNoticeClosedThrough, saveNoticeClosedThrough } from "./noticeDismissal";
import type { ActiveAlarms } from "./useAlarms";

/**
 * The newest unacknowledged alarm, on every screen. It never dismisses itself and makes no
 * sound; while Yamcs is silent it keeps the last alarm, greyed. The Operator can close it: it
 * stays closed, on every screen and after a reload, until a newer alarm arrives. The count in the
 * top bar and S9 still show every alarm waiting.
 */
export function AlarmNotice({ active, onOpen }: { active: ActiveAlarms; onOpen: () => void }) {
  const { mission } = useMissionAddresses();
  const notice = active.alarms && alarmNotice(active.alarms);
  const [acknowledging, setAcknowledging] = useState<string | null>(null);
  const [closedThroughMs, setClosedThroughMs] = useState(() => readNoticeClosedThrough(mission));
  if (!notice || noticeClosed(notice.alarm, closedThroughMs)) return null;
  const key = alarmKey(notice.alarm);
  const tone = notice.alarm.level === "ALARM" ? "alarm" : "warning";

  return (
    <div className={`alarm-notice ${tone}${active.lost ? " greyed" : ""}`}>
      <div className="alarm-notice-head">
        <span className={`chip ${tone}`}>{notice.alarm.level}</span>
        <span className="alarm-notice-parameter">{notice.subject}</span>
        {notice.reading && <span className="alarm-notice-reading">{notice.reading}</span>}
        <button
          type="button"
          className="notice-close alarm-notice-close"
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
      {notice.dumped && <p className="alarm-notice-line">{notice.dumped}</p>}
      {notice.more > 0 && <p className="alarm-notice-line">+{notice.more} more</p>}
      {acknowledging === key ? (
        <AcknowledgeForm
          alarm={notice.alarm}
          disabled={active.lost}
          onAcknowledged={() => setAcknowledging(null)}
          onCancel={() => setAcknowledging(null)}
        />
      ) : (
        <div className="alarm-notice-actions">
          <button
            type="button"
            className="button small"
            disabled={active.lost}
            onClick={() => setAcknowledging(key)}
          >
            Acknowledge
          </button>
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
        </div>
      )}
    </div>
  );
}

"""Archived alarms as the real Yamcs gave them on 2026-10-30, from test_yamcs_alarms.py.

Taken from `GET /yamcs/api/archive/thrax-test/alarms`: a dumped State of charge acknowledged
without a comment, safe mode still waiting, and a State of charge acknowledged with a comment.
Then the ops service's stations Offline event alarm, back to normal and acknowledged.
"""

DUMPED_LOW_CHARGE_ACKNOWLEDGED = {
    "type": "PARAMETER",
    "triggerTime": "2021-11-02T01:30:27.001Z",
    "id": {"name": "/BALKAN2/BAT_SOC"},
    "seqNum": 3,
    "severity": "WARNING",
    "violations": 1,
    "count": 4,
    "acknowledgeInfo": {"acknowledgedBy": "guest", "acknowledgeTime": "2026-10-30T13:54:24.008Z"},
    "parameterDetail": {
        "triggerValue": {
            "id": {"name": "/BALKAN2/BAT_SOC"},
            "rawValue": {"type": "UINT32", "uint32Value": 3000},
            "engValue": {"type": "DOUBLE", "doubleValue": 30.0},
            "acquisitionTime": "2026-10-30T13:49:28.280Z",
            "generationTime": "2021-11-02T01:30:27.001Z",
            "acquisitionStatus": "ACQUIRED",
            "monitoringResult": "WARNING",
            "rangeCondition": "LOW",
        }
    },
    "clearInfo": {
        "clearedBy": "yamcs",
        "clearTime": "2026-10-30T13:54:24.008Z",
        "clearMessage": "cleared due to ack",
    },
    "updateTime": "2021-11-02T01:34:23.001Z",
}

SAFE_MODE_WAITING = {
    "type": "PARAMETER",
    "triggerTime": "2021-11-02T04:34:43.001Z",
    "id": {"name": "/BALKAN2/OBC_MODE"},
    "seqNum": 8,
    "severity": "CRITICAL",
    "violations": 1,
    "count": 2,
    "parameterDetail": {
        "triggerValue": {
            "id": {"name": "/BALKAN2/OBC_MODE"},
            "rawValue": {"type": "UINT32", "uint32Value": 2},
            "engValue": {"type": "ENUMERATED", "stringValue": "SAFE", "sint64Value": "2"},
            "acquisitionTime": "2026-10-30T13:54:22.995Z",
            "generationTime": "2021-11-02T04:34:43.001Z",
            "acquisitionStatus": "ACQUIRED",
            "monitoringResult": "CRITICAL",
        }
    },
    "updateTime": "2021-11-02T04:34:54.001Z",
}

LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT = {
    "type": "PARAMETER",
    "triggerTime": "2021-11-02T04:34:55.001Z",
    "id": {"name": "/BALKAN2/BAT_SOC"},
    "seqNum": 10,
    "severity": "WARNING",
    "violations": 1,
    "count": 1,
    "acknowledgeInfo": {
        "acknowledgedBy": "guest",
        "acknowledgeMessage": "Seen; battery warming up",
        "acknowledgeTime": "2026-10-30T13:54:24.042Z",
    },
    "parameterDetail": {
        "triggerValue": {
            "id": {"name": "/BALKAN2/BAT_SOC"},
            "rawValue": {"type": "UINT32", "uint32Value": 3000},
            "engValue": {"type": "DOUBLE", "doubleValue": 30.0},
            "acquisitionTime": "2026-10-30T13:54:24.036Z",
            "generationTime": "2021-11-02T04:34:55.001Z",
            "acquisitionStatus": "ACQUIRED",
            "monitoringResult": "WARNING",
            "rangeCondition": "LOW",
        }
    },
    "updateTime": "2021-11-02T04:34:55.001Z",
}

STATIONS_OFFLINE_ACKNOWLEDGED = {
    "type": "EVENT",
    "triggerTime": "2026-10-30T14:17:47.580Z",
    "id": {"name": "stations-offline", "namespace": "/yamcs/event/ops"},
    "seqNum": 10,
    "severity": "CRITICAL",
    "violations": 1,
    "count": 2,
    "acknowledgeInfo": {
        "acknowledgedBy": "guest",
        "acknowledgeMessage": "Stations restarted by hand",
        "acknowledgeTime": "2026-10-30T14:17:49.623Z",
    },
    "eventDetail": {
        "triggerEvent": {
            "source": "ops",
            "generationTime": "2026-10-30T14:17:47.580Z",
            "receptionTime": "2026-10-30T14:17:47.580Z",
            "seqNumber": 21,
            "type": "stations-offline",
            "message": "Ground stations Offline: the Ground Station Emulator isn't responding",
            "severity": "CRITICAL",
            "createdBy": "guest",
        }
    },
    "clearInfo": {
        "clearedBy": "yamcs",
        "clearTime": "2026-10-30T14:17:49.623Z",
        "clearMessage": "cleared due to ack",
    },
    "updateTime": "2026-10-30T14:17:48.590Z",
}

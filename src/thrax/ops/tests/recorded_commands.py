"""Command history entries as the Live Mission's Yamcs gave them on 2026-10-30.

Taken from `GET /yamcs/api/archive/thrax/commands`, with the binary attributes left out.
"""

DUMP_COMPLETED = {
    "attr": [
        {"name": "username", "value": {"type": "STRING", "stringValue": "guest"}},
        {"name": "queue", "value": {"type": "STRING", "stringValue": "next-pass"}},
        {"name": "Acknowledge_Queued_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Queued_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:52.572Z",
                "timestampValue": "1793351669572",
            },
        },
        {
            "name": "TransmissionConstraints_Status",
            "value": {"type": "STRING", "stringValue": "NA"},
        },
        {
            "name": "TransmissionConstraints_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:52.592Z",
                "timestampValue": "1793351669592",
            },
        },
        {"name": "Verifier_Acceptance_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Verifier_Acceptance_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:53.006Z",
                "timestampValue": "1793351670006",
            },
        },
        {"name": "Verifier_Completion_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Verifier_Completion_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:53.008Z",
                "timestampValue": "1793351670008",
            },
        },
        {"name": "Acknowledge_Released_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Released_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:52.592Z",
                "timestampValue": "1793351669592",
            },
        },
        {"name": "ccsds-seqcount", "value": {"type": "SINT32", "sint32Value": 0}},
        {"name": "Acknowledge_Sent_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Sent_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:52.927Z",
                "timestampValue": "1793351669927",
            },
        },
        {"name": "CommandComplete_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "CommandComplete_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:13:53.008Z",
                "timestampValue": "1793351670008",
            },
        },
    ],
    "generationTime": "2026-10-30T09:13:52.570Z",
    "id": "1793351669570-172.26.0.8-0",
    "commandName": "/BALKAN2/DUMP",
    "origin": "172.26.0.8",
    "sequenceNumber": 0,
    "assignments": [
        {"name": "apid", "value": {"type": "UINT32", "uint32Value": 100}, "userInput": False},
        {"name": "ack_flags", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "service", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "subtype", "value": {"type": "UINT32", "uint32Value": 9}, "userInput": False},
        {"name": "source_id", "value": {"type": "UINT32", "uint32Value": 0}, "userInput": False},
        {
            "name": "from",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T08:40:00.000Z",
                "timestampValue": "1793349637000",
            },
            "userInput": True,
        },
        {
            "name": "to",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T09:12:00.000Z",
                "timestampValue": "1793351557000",
            },
            "userInput": True,
        },
    ],
}

TX_ON_TIMED_OUT = {
    "attr": [
        {"name": "username", "value": {"type": "STRING", "stringValue": "guest"}},
        {
            "name": "pus11ScheduleAt",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:26:59.599Z",
                "timestampValue": "1793341656599",
            },
        },
        {"name": "queue", "value": {"type": "STRING", "stringValue": "next-pass"}},
        {"name": "Acknowledge_Queued_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Queued_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:01:57.893Z",
                "timestampValue": "1793340154893",
            },
        },
        {
            "name": "TransmissionConstraints_Status",
            "value": {"type": "STRING", "stringValue": "NA"},
        },
        {
            "name": "TransmissionConstraints_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:01:57.911Z",
                "timestampValue": "1793340154911",
            },
        },
        {
            "name": "Verifier_Acceptance_Status",
            "value": {"type": "STRING", "stringValue": "TIMEOUT"},
        },
        {
            "name": "Verifier_Acceptance_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:02:07.939Z",
                "timestampValue": "1793340164939",
            },
        },
        {
            "name": "Verifier_Completion_Status",
            "value": {"type": "STRING", "stringValue": "TIMEOUT"},
        },
        {
            "name": "Verifier_Completion_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:02:27.947Z",
                "timestampValue": "1793340184947",
            },
        },
        {"name": "Acknowledge_Released_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Released_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:01:57.911Z",
                "timestampValue": "1793340154911",
            },
        },
        {"name": "ccsds-seqcount", "value": {"type": "SINT32", "sint32Value": 0}},
        {"name": "pus11Apid", "value": {"type": "SINT32", "sint32Value": 100}},
        {"name": "pus11CcsdsSeqCount", "value": {"type": "SINT32", "sint32Value": 1}},
        {"name": "Acknowledge_Sent_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Sent_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:01:57.983Z",
                "timestampValue": "1793340154983",
            },
        },
    ],
    "generationTime": "2026-10-30T06:01:57.887Z",
    "id": "1793340154887-172.26.0.8-0",
    "commandName": "/BALKAN2/TX_ON",
    "origin": "172.26.0.8",
    "sequenceNumber": 0,
    "assignments": [
        {"name": "apid", "value": {"type": "UINT32", "uint32Value": 100}, "userInput": False},
        {"name": "ack_flags", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "service", "value": {"type": "UINT32", "uint32Value": 8}, "userInput": False},
        {"name": "subtype", "value": {"type": "UINT32", "uint32Value": 1}, "userInput": False},
        {"name": "source_id", "value": {"type": "UINT32", "uint32Value": 0}, "userInput": False},
        {"name": "function_id", "value": {"type": "UINT32", "uint32Value": 2}, "userInput": False},
    ],
}

TX_OFF_REMOVED = {
    "attr": [
        {"name": "username", "value": {"type": "STRING", "stringValue": "guest"}},
        {
            "name": "pus11ScheduleAt",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-29T23:00:00.000Z",
                "timestampValue": "1793314837000",
            },
        },
        {"name": "queue", "value": {"type": "STRING", "stringValue": "next-pass"}},
        {"name": "Acknowledge_Queued_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Queued_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-29T16:04:19.664Z",
                "timestampValue": "1793289896664",
            },
        },
        {"name": "Acknowledge_Released_Status", "value": {"type": "STRING", "stringValue": "NOK"}},
        {
            "name": "Acknowledge_Released_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-29T16:06:02.896Z",
                "timestampValue": "1793289999896",
            },
        },
        {
            "name": "Acknowledge_Released_Message",
            "value": {"type": "STRING", "stringValue": "Rejected by guest"},
        },
        {"name": "CommandComplete_Status", "value": {"type": "STRING", "stringValue": "NOK"}},
        {
            "name": "CommandComplete_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-29T16:06:02.896Z",
                "timestampValue": "1793289999896",
            },
        },
        {
            "name": "CommandComplete_Message",
            "value": {"type": "STRING", "stringValue": "Rejected by guest"},
        },
    ],
    "generationTime": "2026-10-29T16:04:19.660Z",
    "id": "1793289896660-172.26.0.8-0",
    "commandName": "/BALKAN2/TX_OFF",
    "origin": "172.26.0.8",
    "sequenceNumber": 0,
    "assignments": [
        {"name": "apid", "value": {"type": "UINT32", "uint32Value": 100}, "userInput": False},
        {"name": "ack_flags", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "service", "value": {"type": "UINT32", "uint32Value": 8}, "userInput": False},
        {"name": "subtype", "value": {"type": "UINT32", "uint32Value": 1}, "userInput": False},
        {"name": "source_id", "value": {"type": "UINT32", "uint32Value": 0}, "userInput": False},
        {"name": "function_id", "value": {"type": "UINT32", "uint32Value": 3}, "userInput": False},
    ],
}

# Queued at 06:52 and never released: the Yamcs restart that followed lost it.
DUMP_LOST_TO_A_RESTART = {
    "attr": [
        {"name": "username", "value": {"type": "STRING", "stringValue": "guest"}},
        {"name": "queue", "value": {"type": "STRING", "stringValue": "next-pass"}},
        {"name": "Acknowledge_Queued_Status", "value": {"type": "STRING", "stringValue": "OK"}},
        {
            "name": "Acknowledge_Queued_Time",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:52:33.218Z",
                "timestampValue": "1793343190218",
            },
        },
    ],
    "generationTime": "2026-10-30T06:52:33.212Z",
    "id": "1793343190212-172.26.0.8-0",
    "commandName": "/BALKAN2/DUMP",
    "origin": "172.26.0.8",
    "sequenceNumber": 0,
    "assignments": [
        {"name": "apid", "value": {"type": "UINT32", "uint32Value": 100}, "userInput": False},
        {"name": "ack_flags", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "service", "value": {"type": "UINT32", "uint32Value": 15}, "userInput": False},
        {"name": "subtype", "value": {"type": "UINT32", "uint32Value": 9}, "userInput": False},
        {"name": "source_id", "value": {"type": "UINT32", "uint32Value": 0}, "userInput": False},
        {
            "name": "from",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:42:00.000Z",
                "timestampValue": "1793342557000",
            },
            "userInput": True,
        },
        {
            "name": "to",
            "value": {
                "type": "TIMESTAMP",
                "stringValue": "2026-10-30T06:52:33.000Z",
                "timestampValue": "1793343190000",
            },
            "userInput": True,
        },
    ],
}

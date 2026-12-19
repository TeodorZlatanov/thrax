// Answers recorded on 2026-10-31 at 09:15 UTC from the running services, the sources of a handover
// draft from 2026-10-30 09:00 UTC: the pass log, Yamcs's active alarms, command history, queue and
// newest schedule report, and the ops service's Anomalies and notes. The queue and the Onboard
// Schedule were empty.
export const RECORDED_DRAFT_SOURCES = {
  passLog: [
    {
      station_id: "plana",
      station_name: "Plana",
      aos: "2026-10-31T09:14:44.603049Z",
      los: "2026-10-31T09:14:46.616738Z",
      frames_received: 2,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 16.18050534907995,
      best_uplink_margin_db: 26.692030573553765,
      cut: true,
    },
    {
      station_id: "satnogs-4111",
      station_name: "SatNOGS Plyachka",
      aos: "2026-10-31T09:14:44.603049Z",
      los: "2026-10-31T09:14:46.616738Z",
      frames_received: 2,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 0.16902925227524968,
      best_uplink_margin_db: null,
      cut: true,
    },
    {
      station_id: "plana",
      station_name: "Plana",
      aos: "2026-10-31T09:14:21.750560Z",
      los: "2026-10-31T09:14:41.872094Z",
      frames_received: 21,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 16.027237828365358,
      best_uplink_margin_db: 26.538763052839172,
      cut: true,
    },
    {
      station_id: "satnogs-4111",
      station_name: "SatNOGS Plyachka",
      aos: "2026-10-31T09:14:21.750560Z",
      los: "2026-10-31T09:14:41.872094Z",
      frames_received: 21,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 0.01640082096700546,
      best_uplink_margin_db: null,
      cut: true,
    },
    {
      station_id: "plana",
      station_name: "Plana",
      aos: "2026-10-31T09:14:16.777123Z",
      los: "2026-10-31T09:14:18.790228Z",
      frames_received: 3,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 15.256658844013584,
      best_uplink_margin_db: 25.7681840684874,
      cut: true,
    },
    {
      station_id: "satnogs-4111",
      station_name: "SatNOGS Plyachka",
      aos: "2026-10-31T09:14:16.777123Z",
      los: "2026-10-31T09:14:18.790228Z",
      frames_received: 2,
      frames_lost: 1,
      command_frames_sent: 0,
      best_link_margin_db: -0.7513997273479891,
      best_uplink_margin_db: null,
      cut: true,
    },
    {
      station_id: "plana",
      station_name: "Plana",
      aos: "2026-10-31T09:14:07.188985Z",
      los: "2026-10-31T09:14:14.228707Z",
      frames_received: 7,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 15.101761506868383,
      best_uplink_margin_db: 25.6132867313422,
      cut: true,
    },
    {
      station_id: "satnogs-4111",
      station_name: "SatNOGS Plyachka",
      aos: "2026-10-31T09:14:07.188985Z",
      los: "2026-10-31T09:14:14.228707Z",
      frames_received: 5,
      frames_lost: 2,
      command_frames_sent: 0,
      best_link_margin_db: -0.9058144461166524,
      best_uplink_margin_db: null,
      cut: true,
    },
    {
      station_id: "plana",
      station_name: "Plana",
      aos: "2026-10-31T09:13:46.053159Z",
      los: "2026-10-31T09:14:04.197539Z",
      frames_received: 19,
      frames_lost: 0,
      command_frames_sent: 0,
      best_link_margin_db: 14.760587861580332,
      best_uplink_margin_db: 25.272113086054148,
      cut: true,
    },
    {
      station_id: "satnogs-4111",
      station_name: "SatNOGS Plyachka",
      aos: "2026-10-31T09:13:46.053159Z",
      los: "2026-10-31T09:14:04.197539Z",
      frames_received: 12,
      frames_lost: 7,
      command_frames_sent: 0,
      best_link_margin_db: -1.2460017822762257,
      best_uplink_margin_db: null,
      cut: true,
    },
  ],
  realtimeAlarms: {
    alarms: [
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.455Z",
        id: {
          name: "command-failed-1793340154887-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 7,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.455Z",
            receptionTime: "2026-10-30T14:15:49.455Z",
            seqNumber: 14,
            type: "command-failed-1793340154887-172.26.0.8-0",
            message: "Command failed: TX_ON · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.455Z",
            receptionTime: "2026-10-30T14:15:49.455Z",
            seqNumber: 14,
            type: "command-failed-1793340154887-172.26.0.8-0",
            message: "Command failed: TX_ON · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.455Z",
            receptionTime: "2026-10-30T14:15:49.455Z",
            seqNumber: 14,
            type: "command-failed-1793340154887-172.26.0.8-0",
            message: "Command failed: TX_ON · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T15:26:36.007Z",
        id: {
          name: "SEQ_COUNT_JUMP",
          namespace: "/yamcs/event/PusPacketPreprocessor",
        },
        seqNum: 13,
        severity: "WARNING",
        violations: 124,
        count: 124,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "PusPacketPreprocessor",
            generationTime: "2026-10-30T15:26:36.007Z",
            receptionTime: "2026-10-30T15:26:36.007Z",
            seqNumber: 0,
            type: "SEQ_COUNT_JUMP",
            message: "Sequence count jump for apid: 100 old seq: 13607 newseq: 13609",
            severity: "WARNING",
          },
          mostSevereEvent: {
            source: "PusPacketPreprocessor",
            generationTime: "2026-10-30T15:26:36.007Z",
            receptionTime: "2026-10-30T15:26:36.007Z",
            seqNumber: 0,
            type: "SEQ_COUNT_JUMP",
            message: "Sequence count jump for apid: 100 old seq: 13607 newseq: 13609",
            severity: "WARNING",
          },
          currentEvent: {
            source: "PusPacketPreprocessor",
            generationTime: "2026-10-31T09:14:50.003Z",
            receptionTime: "2026-10-31T09:14:50.003Z",
            seqNumber: 63,
            type: "SEQ_COUNT_JUMP",
            message: "Sequence count jump for apid: 100 old seq: 2604 newseq: 2606",
            severity: "WARNING",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.425Z",
        id: {
          name: "command-failed-1793287407342-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 4,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.425Z",
            receptionTime: "2026-10-30T14:15:49.425Z",
            seqNumber: 8,
            type: "command-failed-1793287407342-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.425Z",
            receptionTime: "2026-10-30T14:15:49.425Z",
            seqNumber: 8,
            type: "command-failed-1793287407342-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.425Z",
            receptionTime: "2026-10-30T14:15:49.425Z",
            seqNumber: 8,
            type: "command-failed-1793287407342-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.406Z",
        id: {
          name: "command-failed-1793286822718-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 2,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.406Z",
            receptionTime: "2026-10-30T14:15:49.406Z",
            seqNumber: 4,
            type: "command-failed-1793286822718-172.26.0.8-0",
            message: "Command failed: SET_MODE SAFE · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.406Z",
            receptionTime: "2026-10-30T14:15:49.406Z",
            seqNumber: 4,
            type: "command-failed-1793286822718-172.26.0.8-0",
            message: "Command failed: SET_MODE SAFE · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.406Z",
            receptionTime: "2026-10-30T14:15:49.406Z",
            seqNumber: 4,
            type: "command-failed-1793286822718-172.26.0.8-0",
            message: "Command failed: SET_MODE SAFE · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.415Z",
        id: {
          name: "command-failed-1793287197798-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 3,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.415Z",
            receptionTime: "2026-10-30T14:15:49.415Z",
            seqNumber: 6,
            type: "command-failed-1793287197798-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.415Z",
            receptionTime: "2026-10-30T14:15:49.415Z",
            seqNumber: 6,
            type: "command-failed-1793287197798-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.415Z",
            receptionTime: "2026-10-30T14:15:49.415Z",
            seqNumber: 6,
            type: "command-failed-1793287197798-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.463Z",
        id: {
          name: "command-failed-1793340154959-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 8,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.463Z",
            receptionTime: "2026-10-30T14:15:49.463Z",
            seqNumber: 16,
            type: "command-failed-1793340154959-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.463Z",
            receptionTime: "2026-10-30T14:15:49.463Z",
            seqNumber: 16,
            type: "command-failed-1793340154959-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.463Z",
            receptionTime: "2026-10-30T14:15:49.463Z",
            seqNumber: 16,
            type: "command-failed-1793340154959-172.26.0.8-0",
            message: "Command failed: TX_OFF · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.394Z",
        id: {
          name: "command-failed-1793283929188-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 1,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.394Z",
            receptionTime: "2026-10-30T14:15:49.394Z",
            seqNumber: 2,
            type: "command-failed-1793283929188-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.394Z",
            receptionTime: "2026-10-30T14:15:49.394Z",
            seqNumber: 2,
            type: "command-failed-1793283929188-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.394Z",
            receptionTime: "2026-10-30T14:15:49.394Z",
            seqNumber: 2,
            type: "command-failed-1793283929188-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.436Z",
        id: {
          name: "command-failed-1793289915647-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 5,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.436Z",
            receptionTime: "2026-10-30T14:15:49.436Z",
            seqNumber: 10,
            type: "command-failed-1793289915647-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.436Z",
            receptionTime: "2026-10-30T14:15:49.436Z",
            seqNumber: 10,
            type: "command-failed-1793289915647-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.436Z",
            receptionTime: "2026-10-30T14:15:49.436Z",
            seqNumber: 10,
            type: "command-failed-1793289915647-172.26.0.8-0",
            message: "Command failed: PING · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
      {
        type: "EVENT",
        triggerTime: "2026-10-30T14:15:49.446Z",
        id: {
          name: "command-failed-1793290302011-172.26.0.8-0",
          namespace: "/yamcs/event/ops",
        },
        seqNum: 6,
        severity: "WARNING",
        violations: 1,
        count: 1,
        notificationType: "ACTIVE",
        eventDetail: {
          triggerEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.446Z",
            receptionTime: "2026-10-30T14:15:49.446Z",
            seqNumber: 12,
            type: "command-failed-1793290302011-172.26.0.8-0",
            message: "Command failed: SCHEDULE_DELETE 100 0 · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          mostSevereEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.446Z",
            receptionTime: "2026-10-30T14:15:49.446Z",
            seqNumber: 12,
            type: "command-failed-1793290302011-172.26.0.8-0",
            message: "Command failed: SCHEDULE_DELETE 100 0 · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
          currentEvent: {
            source: "ops",
            generationTime: "2026-10-30T14:15:49.446Z",
            receptionTime: "2026-10-30T14:15:49.446Z",
            seqNumber: 12,
            type: "command-failed-1793290302011-172.26.0.8-0",
            message: "Command failed: SCHEDULE_DELETE 100 0 · TIMED OUT",
            severity: "WARNING",
            createdBy: "guest",
          },
        },
        processOK: false,
        triggered: true,
        acknowledged: false,
        readonly: false,
        pending: false,
      },
    ],
  },
  anomalies: [
    {
      number: 3,
      title: "DUMP 2026-10-31T06:54:00Z 2026-10-31T08:54:00Z · COMPLETED",
      state: "OPEN",
      opened_at: "2026-10-31T09:09:32.570791Z",
      changed_at: "2026-10-31T09:09:32.570791Z",
      mission: "live",
    },
    {
      number: 2,
      title: "Sequence count jump for apid: 100 old seq: 13607 newseq: 13609",
      state: "OPEN",
      opened_at: "2026-10-31T09:09:20.756342Z",
      changed_at: "2026-10-31T09:09:20.756342Z",
      mission: "live",
    },
    {
      number: 1,
      title: "Browser test: sequence count jump on APID 100",
      state: "OPEN",
      opened_at: "2026-10-31T08:55:57.182348Z",
      changed_at: "2026-10-31T08:56:19.483946Z",
      mission: "live",
    },
  ],
  history: {
    entry: [
      {
        commandId: {
          generationTime: "1793436896302",
          origin: "172.26.0.11",
          sequenceNumber: 0,
          commandName: "/BALKAN2/DUMP",
        },
        attr: [
          {
            name: "unprocessedBinary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAALw8JAAABWBBTGlgQbzo=",
            },
          },
          {
            name: "binary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAPLw8JAAABWBBTGlgQbzqfDA==",
            },
          },
          {
            name: "username",
            value: {
              type: "STRING",
              stringValue: "guest",
            },
          },
          {
            name: "queue",
            value: {
              type: "STRING",
              stringValue: "next-pass",
            },
          },
          {
            name: "Acknowledge_Queued_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Queued_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.304Z",
              timestampValue: "1793436896304",
            },
          },
          {
            name: "TransmissionConstraints_Status",
            value: {
              type: "STRING",
              stringValue: "NA",
            },
          },
          {
            name: "TransmissionConstraints_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.316Z",
              timestampValue: "1793436896316",
            },
          },
          {
            name: "Verifier_Acceptance_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Acceptance_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.006Z",
              timestampValue: "1793436897006",
            },
          },
          {
            name: "Verifier_Completion_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Completion_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.007Z",
              timestampValue: "1793436897007",
            },
          },
          {
            name: "Acknowledge_Released_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Released_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.316Z",
              timestampValue: "1793436896316",
            },
          },
          {
            name: "ccsds-seqcount",
            value: {
              type: "SINT32",
              sint32Value: 0,
            },
          },
          {
            name: "Acknowledge_Sent_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Sent_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.692Z",
              timestampValue: "1793436896692",
            },
          },
          {
            name: "CommandComplete_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "CommandComplete_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.008Z",
              timestampValue: "1793436897008",
            },
          },
        ],
        generationTime: "2026-10-31T08:54:19.302Z",
        id: "1793436896302-172.26.0.11-0",
        commandName: "/BALKAN2/DUMP",
        origin: "172.26.0.11",
        sequenceNumber: 0,
        assignments: [
          {
            name: "apid",
            value: {
              type: "UINT32",
              uint32Value: 100,
            },
            userInput: false,
          },
          {
            name: "ack_flags",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "service",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "subtype",
            value: {
              type: "UINT32",
              uint32Value: 9,
            },
            userInput: false,
          },
          {
            name: "source_id",
            value: {
              type: "UINT32",
              uint32Value: 0,
            },
            userInput: false,
          },
          {
            name: "from",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T06:54:00.000Z",
              timestampValue: "1793429677000",
            },
            userInput: true,
          },
          {
            name: "to",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:00.000Z",
              timestampValue: "1793436877000",
            },
            userInput: true,
          },
        ],
      },
      {
        commandId: {
          generationTime: "1793351669570",
          origin: "172.26.0.8",
          sequenceNumber: 0,
          commandName: "/BALKAN2/DUMP",
        },
        attr: [
          {
            name: "unprocessedBinary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAALw8JAAABWA8aclgPIfI=",
            },
          },
          {
            name: "binary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAPLw8JAAABWA8aclgPIfICSA==",
            },
          },
          {
            name: "username",
            value: {
              type: "STRING",
              stringValue: "guest",
            },
          },
          {
            name: "queue",
            value: {
              type: "STRING",
              stringValue: "next-pass",
            },
          },
          {
            name: "Acknowledge_Queued_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Queued_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.572Z",
              timestampValue: "1793351669572",
            },
          },
          {
            name: "TransmissionConstraints_Status",
            value: {
              type: "STRING",
              stringValue: "NA",
            },
          },
          {
            name: "TransmissionConstraints_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.592Z",
              timestampValue: "1793351669592",
            },
          },
          {
            name: "Verifier_Acceptance_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Acceptance_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.006Z",
              timestampValue: "1793351670006",
            },
          },
          {
            name: "Verifier_Completion_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Completion_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.008Z",
              timestampValue: "1793351670008",
            },
          },
          {
            name: "Acknowledge_Released_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Released_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.592Z",
              timestampValue: "1793351669592",
            },
          },
          {
            name: "ccsds-seqcount",
            value: {
              type: "SINT32",
              sint32Value: 0,
            },
          },
          {
            name: "Acknowledge_Sent_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Sent_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.927Z",
              timestampValue: "1793351669927",
            },
          },
          {
            name: "CommandComplete_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "CommandComplete_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.008Z",
              timestampValue: "1793351670008",
            },
          },
        ],
        generationTime: "2026-10-30T09:13:52.570Z",
        id: "1793351669570-172.26.0.8-0",
        commandName: "/BALKAN2/DUMP",
        origin: "172.26.0.8",
        sequenceNumber: 0,
        assignments: [
          {
            name: "apid",
            value: {
              type: "UINT32",
              uint32Value: 100,
            },
            userInput: false,
          },
          {
            name: "ack_flags",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "service",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "subtype",
            value: {
              type: "UINT32",
              uint32Value: 9,
            },
            userInput: false,
          },
          {
            name: "source_id",
            value: {
              type: "UINT32",
              uint32Value: 0,
            },
            userInput: false,
          },
          {
            name: "from",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T08:40:00.000Z",
              timestampValue: "1793349637000",
            },
            userInput: true,
          },
          {
            name: "to",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:12:00.000Z",
              timestampValue: "1793351557000",
            },
            userInput: true,
          },
        ],
      },
    ],
    commands: [
      {
        commandId: {
          generationTime: "1793436896302",
          origin: "172.26.0.11",
          sequenceNumber: 0,
          commandName: "/BALKAN2/DUMP",
        },
        attr: [
          {
            name: "unprocessedBinary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAALw8JAAABWBBTGlgQbzo=",
            },
          },
          {
            name: "binary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAPLw8JAAABWBBTGlgQbzqfDA==",
            },
          },
          {
            name: "username",
            value: {
              type: "STRING",
              stringValue: "guest",
            },
          },
          {
            name: "queue",
            value: {
              type: "STRING",
              stringValue: "next-pass",
            },
          },
          {
            name: "Acknowledge_Queued_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Queued_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.304Z",
              timestampValue: "1793436896304",
            },
          },
          {
            name: "TransmissionConstraints_Status",
            value: {
              type: "STRING",
              stringValue: "NA",
            },
          },
          {
            name: "TransmissionConstraints_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.316Z",
              timestampValue: "1793436896316",
            },
          },
          {
            name: "Verifier_Acceptance_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Acceptance_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.006Z",
              timestampValue: "1793436897006",
            },
          },
          {
            name: "Verifier_Completion_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Completion_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.007Z",
              timestampValue: "1793436897007",
            },
          },
          {
            name: "Acknowledge_Released_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Released_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.316Z",
              timestampValue: "1793436896316",
            },
          },
          {
            name: "ccsds-seqcount",
            value: {
              type: "SINT32",
              sint32Value: 0,
            },
          },
          {
            name: "Acknowledge_Sent_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Sent_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:19.692Z",
              timestampValue: "1793436896692",
            },
          },
          {
            name: "CommandComplete_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "CommandComplete_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:20.008Z",
              timestampValue: "1793436897008",
            },
          },
        ],
        generationTime: "2026-10-31T08:54:19.302Z",
        id: "1793436896302-172.26.0.11-0",
        commandName: "/BALKAN2/DUMP",
        origin: "172.26.0.11",
        sequenceNumber: 0,
        assignments: [
          {
            name: "apid",
            value: {
              type: "UINT32",
              uint32Value: 100,
            },
            userInput: false,
          },
          {
            name: "ack_flags",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "service",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "subtype",
            value: {
              type: "UINT32",
              uint32Value: 9,
            },
            userInput: false,
          },
          {
            name: "source_id",
            value: {
              type: "UINT32",
              uint32Value: 0,
            },
            userInput: false,
          },
          {
            name: "from",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T06:54:00.000Z",
              timestampValue: "1793429677000",
            },
            userInput: true,
          },
          {
            name: "to",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-31T08:54:00.000Z",
              timestampValue: "1793436877000",
            },
            userInput: true,
          },
        ],
      },
      {
        commandId: {
          generationTime: "1793351669570",
          origin: "172.26.0.8",
          sequenceNumber: 0,
          commandName: "/BALKAN2/DUMP",
        },
        attr: [
          {
            name: "unprocessedBinary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAALw8JAAABWA8aclgPIfI=",
            },
          },
          {
            name: "binary",
            value: {
              type: "BINARY",
              binaryValue: "GGTAAAAPLw8JAAABWA8aclgPIfICSA==",
            },
          },
          {
            name: "username",
            value: {
              type: "STRING",
              stringValue: "guest",
            },
          },
          {
            name: "queue",
            value: {
              type: "STRING",
              stringValue: "next-pass",
            },
          },
          {
            name: "Acknowledge_Queued_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Queued_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.572Z",
              timestampValue: "1793351669572",
            },
          },
          {
            name: "TransmissionConstraints_Status",
            value: {
              type: "STRING",
              stringValue: "NA",
            },
          },
          {
            name: "TransmissionConstraints_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.592Z",
              timestampValue: "1793351669592",
            },
          },
          {
            name: "Verifier_Acceptance_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Acceptance_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.006Z",
              timestampValue: "1793351670006",
            },
          },
          {
            name: "Verifier_Completion_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Verifier_Completion_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.008Z",
              timestampValue: "1793351670008",
            },
          },
          {
            name: "Acknowledge_Released_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Released_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.592Z",
              timestampValue: "1793351669592",
            },
          },
          {
            name: "ccsds-seqcount",
            value: {
              type: "SINT32",
              sint32Value: 0,
            },
          },
          {
            name: "Acknowledge_Sent_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "Acknowledge_Sent_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:52.927Z",
              timestampValue: "1793351669927",
            },
          },
          {
            name: "CommandComplete_Status",
            value: {
              type: "STRING",
              stringValue: "OK",
            },
          },
          {
            name: "CommandComplete_Time",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:13:53.008Z",
              timestampValue: "1793351670008",
            },
          },
        ],
        generationTime: "2026-10-30T09:13:52.570Z",
        id: "1793351669570-172.26.0.8-0",
        commandName: "/BALKAN2/DUMP",
        origin: "172.26.0.8",
        sequenceNumber: 0,
        assignments: [
          {
            name: "apid",
            value: {
              type: "UINT32",
              uint32Value: 100,
            },
            userInput: false,
          },
          {
            name: "ack_flags",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "service",
            value: {
              type: "UINT32",
              uint32Value: 15,
            },
            userInput: false,
          },
          {
            name: "subtype",
            value: {
              type: "UINT32",
              uint32Value: 9,
            },
            userInput: false,
          },
          {
            name: "source_id",
            value: {
              type: "UINT32",
              uint32Value: 0,
            },
            userInput: false,
          },
          {
            name: "from",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T08:40:00.000Z",
              timestampValue: "1793349637000",
            },
            userInput: true,
          },
          {
            name: "to",
            value: {
              type: "TIMESTAMP",
              stringValue: "2026-10-30T09:12:00.000Z",
              timestampValue: "1793351557000",
            },
            userInput: true,
          },
        ],
      },
    ],
  },
  queue: {},
  scheduleReport: {},
  notes: [
    {
      id: 1,
      at: "2026-10-30T12:36:35.168306Z",
      kind: "note",
      text: "Battery fell to 86% through the eclipse; watching it next Pass.",
      subject_kind: null,
      subject_id: null,
      corrects_entry_id: null,
      mission: "live",
    },
    {
      id: 2,
      at: "2026-10-30T12:36:35.411803Z",
      kind: "note",
      text: "Correction to the note of 12:36 UTC: it was 84%, not 86%.",
      subject_kind: null,
      subject_id: null,
      corrects_entry_id: 1,
      mission: "live",
    },
    {
      id: 3,
      at: "2026-10-30T12:36:46.656311Z",
      kind: "note",
      text: "Correction: this note and its correction were written by the Stage 16 browser check. They are not an observation of BALKAN-2-SIM.",
      subject_kind: null,
      subject_id: null,
      corrects_entry_id: 1,
      mission: "live",
    },
  ],
};

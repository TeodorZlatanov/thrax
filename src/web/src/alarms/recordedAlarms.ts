// The real Yamcs's active alarms on the thrax-test instance, 2026-10-30, from test_yamcs_alarms.py:
// safe mode still in SAFE, and a State of charge that fell to 10% and is back in limits.
export const RECORDED_ALARMS = {
  alarms: [
    {
      type: "PARAMETER",
      triggerTime: "2021-11-02T04:17:37.001Z",
      id: {
        name: "OBC_MODE",
        namespace: "/BALKAN2",
      },
      seqNum: 10,
      severity: "CRITICAL",
      violations: 1,
      count: 1,
      notificationType: "ACTIVE",
      parameterDetail: {
        triggerValue: {
          id: {
            name: "/BALKAN2/OBC_MODE",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 2,
          },
          engValue: {
            type: "ENUMERATED",
            stringValue: "SAFE",
            sint64Value: "2",
          },
          acquisitionTime: "2026-10-30T13:37:16.428Z",
          generationTime: "2021-11-02T04:17:37.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "CRITICAL",
        },
        mostSevereValue: {
          id: {
            name: "/BALKAN2/OBC_MODE",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 2,
          },
          engValue: {
            type: "ENUMERATED",
            stringValue: "SAFE",
            sint64Value: "2",
          },
          acquisitionTime: "2026-10-30T13:37:16.428Z",
          generationTime: "2021-11-02T04:17:37.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "CRITICAL",
        },
        currentValue: {
          id: {
            name: "/BALKAN2/OBC_MODE",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 2,
          },
          engValue: {
            type: "ENUMERATED",
            stringValue: "SAFE",
            sint64Value: "2",
          },
          acquisitionTime: "2026-10-30T13:37:16.428Z",
          generationTime: "2021-11-02T04:17:37.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "CRITICAL",
        },
        parameter: {
          name: "OBC_MODE",
          qualifiedName: "/BALKAN2/OBC_MODE",
          shortDescription: "Onboard computer mode",
          type: {
            engType: "enumeration",
            name: "onboard_mode",
            qualifiedName: "/BALKAN2/onboard_mode",
          },
          dataSource: "TELEMETERED",
        },
      },
      processOK: false,
      triggered: true,
      acknowledged: false,
      readonly: false,
      pending: false,
    },
    {
      type: "PARAMETER",
      triggerTime: "2021-11-02T04:17:27.001Z",
      id: {
        name: "BAT_SOC",
        namespace: "/BALKAN2",
      },
      seqNum: 9,
      severity: "CRITICAL",
      violations: 1,
      count: 3,
      notificationType: "ACTIVE",
      parameterDetail: {
        triggerValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 1000,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 10.0,
          },
          acquisitionTime: "2026-10-30T13:37:16.405Z",
          generationTime: "2021-11-02T04:17:27.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "CRITICAL",
          rangeCondition: "LOW",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        mostSevereValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 1000,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 10.0,
          },
          acquisitionTime: "2026-10-30T13:37:16.405Z",
          generationTime: "2021-11-02T04:17:27.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "CRITICAL",
          rangeCondition: "LOW",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        currentValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 8725,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 87.25,
          },
          acquisitionTime: "2026-10-30T13:37:16.428Z",
          generationTime: "2021-11-02T04:17:37.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "IN_LIMITS",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        parameter: {
          name: "BAT_SOC",
          qualifiedName: "/BALKAN2/BAT_SOC",
          shortDescription: "State of charge",
          type: {
            engType: "float",
            unitSet: [
              {
                unit: "%",
              },
            ],
            name: "state_of_charge",
            qualifiedName: "/BALKAN2/state_of_charge",
          },
          dataSource: "TELEMETERED",
        },
      },
      processOK: true,
      triggered: false,
      acknowledged: false,
      readonly: false,
      pending: false,
    },
  ],
} as const;

// The dump processor's answer, from the same run: a State of charge of 30% recorded at 01:30:27
// UTC that came down in a Dump.
export const RECORDED_DUMP_ALARMS = {
  alarms: [
    {
      type: "PARAMETER",
      triggerTime: "2021-11-02T01:30:27.001Z",
      id: {
        name: "BAT_SOC",
        namespace: "/BALKAN2",
      },
      seqNum: 3,
      severity: "WARNING",
      violations: 1,
      count: 3,
      notificationType: "ACTIVE",
      parameterDetail: {
        triggerValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 3000,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 30.0,
          },
          acquisitionTime: "2026-10-30T13:49:28.280Z",
          generationTime: "2021-11-02T01:30:27.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "WARNING",
          rangeCondition: "LOW",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        mostSevereValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 3000,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 30.0,
          },
          acquisitionTime: "2026-10-30T13:49:28.280Z",
          generationTime: "2021-11-02T01:30:27.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "WARNING",
          rangeCondition: "LOW",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        currentValue: {
          id: {
            name: "/BALKAN2/BAT_SOC",
          },
          rawValue: {
            type: "UINT32",
            uint32Value: 8725,
          },
          engValue: {
            type: "DOUBLE",
            doubleValue: 87.25,
          },
          acquisitionTime: "2026-10-30T13:49:34.500Z",
          generationTime: "2020-10-31T23:29:34.001Z",
          acquisitionStatus: "ACQUIRED",
          monitoringResult: "IN_LIMITS",
          alarmRange: [
            {
              level: "WARNING",
              minInclusive: 40.0,
            },
            {
              level: "CRITICAL",
              minInclusive: 20.0,
            },
          ],
        },
        parameter: {
          name: "BAT_SOC",
          qualifiedName: "/BALKAN2/BAT_SOC",
          shortDescription: "State of charge",
          type: {
            engType: "float",
            unitSet: [
              {
                unit: "%",
              },
            ],
            name: "state_of_charge",
            qualifiedName: "/BALKAN2/state_of_charge",
          },
          dataSource: "TELEMETERED",
        },
      },
      processOK: true,
      triggered: false,
      acknowledged: false,
      readonly: false,
      pending: false,
    },
  ],
} as const;

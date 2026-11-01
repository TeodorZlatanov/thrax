"""Open-Meteo's historical weather API answers, recorded on 2026-11-01 for the client tests."""

CHENGDU_30_OCT = (
    '{"latitude":30.615112,"longitude":104.098946,"generationtime_ms":0.04565715789794922,'
    '"utc_offset_seconds":0,"timezone":"GMT","timezone_abbreviation":"GMT","elevation":508.0,'
    '"hourly_units":{"time":"iso8601","cloud_cover":"%"},"hourly":{"time":["2026-10-30T00:00",'
    '"2026-10-30T01:00","2026-10-30T02:00","2026-10-30T03:00","2026-10-30T04:00",'
    '"2026-10-30T05:00","2026-10-30T06:00","2026-10-30T07:00","2026-10-30T08:00",'
    '"2026-10-30T09:00","2026-10-30T10:00","2026-10-30T11:00","2026-10-30T12:00",'
    '"2026-10-30T13:00","2026-10-30T14:00","2026-10-30T15:00","2026-10-30T16:00",'
    '"2026-10-30T17:00","2026-10-30T18:00","2026-10-30T19:00","2026-10-30T20:00",'
    '"2026-10-30T21:00","2026-10-30T22:00","2026-10-30T23:00"],"cloud_cover":[7,12,21,27,3,79,'
    "55,91,72,70,59,23,36,32,49,36,17,11,4,3,14,39,56,88]}}"
)
"""The archive's answer for 30.6° N 104.1° E, around Chengdu, on 30 Oct 2026, every hour."""

A_DAY_TOO_LATE = (
    '{"error":true,"reason":"Parameter \'start_date\' is out of allowed range from 1940-01-01 to'
    ' 2026-11-01"}'
)
"""The archive's 400 answer for a day after today."""

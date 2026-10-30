"""Value ranges as the Live Mission's Yamcs gave them on 2026-10-30.

`GET /yamcs/api/archive/thrax/parameters/BALKAN2/ADCS_MODE/ranges` from 08:12 to 09:20 UTC. Before
08:40 the archive holds packets decoded against an earlier Housekeeping layout: UNDEF, with
one-sample flickers of real mode names. At 08:40 the Stage 12 upgrade's packets begin: SUN, then
DETUMBLE from 08:43 after the restart, then SUN from 09:13.
"""

ADCS_MODE_RANGES = {
    "range": [
        {
            "count": 43,
            "engValues": [{"type": "STRING", "stringValue": "UNDEF"}],
            "counts": [43],
            "start": "2026-10-30T08:12:00.043Z",
            "stop": "2026-10-30T08:12:49.043Z",
            "otherCount": 0,
        },
        {
            "count": 1,
            "engValues": [{"type": "STRING", "stringValue": "NONE"}],
            "counts": [1],
            "start": "2026-10-30T08:12:49.043Z",
            "stop": "2026-10-30T08:12:50.043Z",
            "otherCount": 0,
        },
        {
            "count": 3,
            "engValues": [{"type": "STRING", "stringValue": "UNDEF"}],
            "counts": [3],
            "start": "2026-10-30T08:12:50.043Z",
            "stop": "2026-10-30T08:12:53.043Z",
            "otherCount": 0,
        },
        {
            "count": 1,
            "engValues": [{"type": "STRING", "stringValue": "NADIR"}],
            "counts": [1],
            "start": "2026-10-30T08:12:53.043Z",
            "stop": "2026-10-30T08:12:54.043Z",
            "otherCount": 0,
        },
        {
            "count": 3,
            "engValues": [{"type": "STRING", "stringValue": "UNDEF"}],
            "counts": [3],
            "start": "2026-10-30T08:12:54.043Z",
            "stop": "2026-10-30T08:12:57.044Z",
            "otherCount": 0,
        },
        {
            "count": 1,
            "engValues": [{"type": "STRING", "stringValue": "NADIR"}],
            "counts": [1],
            "start": "2026-10-30T08:12:57.044Z",
            "stop": "2026-10-30T08:12:58.044Z",
            "otherCount": 0,
        },
        {
            "count": 111,
            "engValues": [{"type": "STRING", "stringValue": "UNDEF"}],
            "counts": [111],
            "start": "2026-10-30T08:12:58.044Z",
            "stop": "2026-10-30T08:14:52.045Z",
            "otherCount": 0,
        },
        {
            "count": 1,
            "engValues": [{"type": "STRING", "stringValue": "DETUMBLE"}],
            "counts": [1],
            "start": "2026-10-30T08:14:52.045Z",
            "stop": "2026-10-30T08:14:53.045Z",
            "otherCount": 0,
        },
        {
            "count": 23,
            "engValues": [{"type": "STRING", "stringValue": "UNDEF"}],
            "counts": [23],
            "start": "2026-10-30T08:14:53.045Z",
            "stop": "2026-10-30T08:40:00.062Z",
            "otherCount": 0,
        },
        {
            "count": 3,
            "engValues": [{"type": "STRING", "stringValue": "SUN"}],
            "counts": [3],
            "start": "2026-10-30T08:40:00.062Z",
            "stop": "2026-10-30T08:43:00.064Z",
            "otherCount": 0,
        },
        {
            "count": 6,
            "engValues": [{"type": "STRING", "stringValue": "DETUMBLE"}],
            "counts": [6],
            "start": "2026-10-30T08:43:00.064Z",
            "stop": "2026-10-30T09:13:00.085Z",
            "otherCount": 0,
        },
        {
            "count": 420,
            "engValues": [{"type": "STRING", "stringValue": "SUN"}],
            "counts": [420],
            "start": "2026-10-30T09:13:00.085Z",
            "stop": "2026-10-30T09:19:59.090Z",
            "otherCount": 0,
        },
    ]
}

"""Earth Search answers, recorded on 2026-12-13 less what Thrax never reads."""

SOFIA_YEAR = {
    "type": "FeatureCollection",
    "features": [
        {
            "type": "Feature",
            "id": "S2B_T34TFN_20261213T092313_L2A",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [22.23382429070932, 43.3461908738427],
                        [22.21429944777711, 42.35765032820927],
                        [23.546618808792147, 42.33579150553606],
                        [23.587523481060686, 43.32356787944123],
                        [22.23382429070932, 43.3461908738427],
                    ]
                ],
            },
            "properties": {
                "datetime": "2026-12-13T09:28:40.232000Z",
                "eo:cloud_cover": 2.087532,
                "s2:datatake_id": "GS2B_20261213T092319_051027_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/34/T/FN/2026/12/S2B_T34TFN_20261213T092313_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T34TGN_20261213T092313_L2A",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [23.46630109963297, 43.32624770923024],
                        [23.427308023341283, 42.33838084258197],
                        [24.757846874297115, 42.30246099916119],
                        [24.818110841665202, 43.289073225234084],
                        [23.46630109963297, 43.32624770923024],
                    ]
                ],
            },
            "properties": {
                "datetime": "2026-12-13T09:28:36.836000Z",
                "eo:cloud_cover": 3.86086,
                "s2:datatake_id": "GS2B_20261213T092319_051027_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/34/T/GN/2026/12/S2B_T34TGN_20261213T092313_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T34TFN_20261203T092253_L2A",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [22.23382429070932, 43.3461908738427],
                        [22.21493137590477, 42.39044061366858],
                        [22.447716232941957, 42.35494024396971],
                        [23.546618808792147, 42.33579150553606],
                        [23.587523481060686, 43.32356787944123],
                        [22.23382429070932, 43.3461908738427],
                    ]
                ],
            },
            "properties": {
                "datetime": "2026-12-03T09:28:41.129000Z",
                "eo:cloud_cover": 0.47784,
                "s2:datatake_id": "GS2B_20261203T092259_050884_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/34/T/FN/2026/12/S2B_T34TFN_20261203T092253_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T34TGN_20261203T092253_L2A",
            "geometry": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [23.46630109963297, 43.32624770923024],
                        [23.427308023341283, 42.33838084258197],
                        [24.757846874297115, 42.30246099916119],
                        [24.818110841665202, 43.289073225234084],
                        [23.46630109963297, 43.32624770923024],
                    ]
                ],
            },
            "properties": {
                "datetime": "2026-12-03T09:28:37.757000Z",
                "eo:cloud_cover": 0.264246,
                "s2:datatake_id": "GS2B_20261203T092259_050884_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/34/T/GN/2026/12/S2B_T34TGN_20261203T092253_L2A/TCI.tif"
                }
            },
        },
    ],
}
"""The newest four scenes under 10% cloud that touch a square of Sofia, over two tiles."""

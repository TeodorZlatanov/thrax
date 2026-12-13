"""Earth Search answers, recorded on 2026-12-13 less what Thrax never reads."""

from typing import Any

SOFIA_YEAR = {
    "type": "FeatureCollection",
    "numberMatched": 4,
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

CHENGDU_YEAR: dict[str, Any] = {
    "type": "FeatureCollection",
    "numberMatched": 24,
    "features": [
        {
            "type": "Feature",
            "id": "S2C_T48RVU_20261020T035923_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548843818897, 29.73908453650223],
                        [104.2610321459731, 30.730957287240948],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-10-20T03:59:44.189000Z",
                "s2:datatake_id": "GS2C_20261020T034751_011085_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/10/S2C_T48RVU_20261020T035923_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RVV_20261020T035923_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95601161568817, 30.64153814044452],
                        [104.23583105742892, 30.644023038117172],
                        [104.45686383256361, 31.40011548736125],
                        [103.94624554277584, 31.530643148131347],
                        [103.95601161568817, 30.64153814044452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-10-20T03:59:33.301000Z",
                "s2:datatake_id": "GS2C_20261020T034751_011085_N05.13",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/10/S2C_T48RVV_20261020T035923_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RUU_20260905T035011_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [102.9114072603391, 30.716254813447243],
                        [102.93221485415461, 29.72696011650213],
                        [103.98116210458028, 29.739373718722216],
                        [104.0645112067985, 30.02955166950974],
                        [104.0578192812074, 30.72964115316273],
                        [102.9114072603391, 30.716254813447243],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-05T03:59:46.864000Z",
                "s2:datatake_id": "GS2B_20260905T034529_049608_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UU/2026/9/S2B_T48RUU_20260905T035011_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVU_20260905T035011_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548856351319, 29.73907232649818],
                        [103.98130797962034, 29.7395381463308],
                        [104.26729900667021, 30.730992817690037],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-05T03:59:41.304000Z",
                "s2:datatake_id": "GS2B_20260905T034529_049608_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/9/S2B_T48RVU_20260905T035011_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVV_20260905T035011_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.95601161569618, 30.641538139702305],
                        [104.24237696621475, 30.644057280358478],
                        [104.53237054933447, 31.63468172194995],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-05T03:59:28.729000Z",
                "s2:datatake_id": "GS2B_20260905T034529_049608_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/9/S2B_T48RVV_20260905T035011_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2A_T48RVU_20260902T035800_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548840418723, 29.739087849202143],
                        [103.98197952595234, 29.74178997329821],
                        [104.26729901356572, 30.730992817728968],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-02T03:59:58.982000Z",
                "s2:datatake_id": "GS2A_20260902T035201_058474_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/9/S2A_T48RVU_20260902T035800_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2A_T48RVV_20260902T035800_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.95601161585529, 30.641538124887955],
                        [104.24198729411569, 30.64369987096659],
                        [104.53173792745082, 31.6346794033353],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-02T03:59:46.436000Z",
                "s2:datatake_id": "GS2A_20260902T035201_058474_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/9/S2A_T48RVV_20260902T035800_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVU_20260902T034240_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96549783025205, 29.73816947188942],
                        [105.10092449783667, 29.742174307399875],
                        [105.10194188171681, 30.733020973424],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-02T03:49:47.707000Z",
                "s2:datatake_id": "GS2B_20260902T033529_049565_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/9/S2B_T48RVU_20260902T034240_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVV_20260902T034240_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.9560213067922, 30.640635895864268],
                        [105.10184921520056, 30.64478777352408],
                        [105.10291358823673, 31.635496614533505],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-09-02T03:49:33.136000Z",
                "s2:datatake_id": "GS2B_20260902T033529_049565_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/9/S2B_T48RVV_20260902T034240_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RVV_20260831T035747_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.95601161569334, 30.641538139961725],
                        [104.24125696193653, 30.64405447297104],
                        [104.53110517350416, 31.63467708110104],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-31T03:59:29.295000Z",
                "s2:datatake_id": "GS2C_20260831T034531_010370_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/8/S2C_T48RVV_20260831T035747_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2A_T48RVU_20260813T035747_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548853049313, 29.739075543551884],
                        [103.98762855227761, 29.742008917151665],
                        [104.27293924713342, 30.731024536730725],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-13T04:00:00.218000Z",
                "s2:datatake_id": "GS2A_20260813T035201_058188_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/8/S2A_T48RVU_20260813T035747_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVU_20260813T034618_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96549783025205, 29.73816947188942],
                        [105.10092449783667, 29.742174307399875],
                        [105.10194188171681, 30.733020973424],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-13T03:49:48.620000Z",
                "s2:datatake_id": "GS2B_20260813T033529_049279_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/8/S2B_T48RVU_20260813T034618_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVV_20260813T034618_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.9560213067922, 30.640635895864268],
                        [105.10184921520056, 30.64478777352408],
                        [105.10291358823673, 31.635496614533505],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-13T03:49:34.056000Z",
                "s2:datatake_id": "GS2B_20260813T033529_049279_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/8/S2B_T48RVV_20260813T034618_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RUU_20260803T034424_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.6410764425782, 30.725946652591155],
                        [103.38752069856764, 29.732389164314206],
                        [104.06722063067252, 29.738925546570467],
                        [104.0578192812074, 30.72964115316273],
                        [103.6410764425782, 30.725946652591155],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-03T03:49:53.534000Z",
                "s2:datatake_id": "GS2B_20260803T033539_049136_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UU/2026/8/S2B_T48RUU_20260803T034424_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVU_20260803T034424_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96549783025205, 29.73816947188942],
                        [105.10092449783667, 29.742174307399875],
                        [105.10194188171681, 30.733020973424],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-03T03:49:50.539000Z",
                "s2:datatake_id": "GS2B_20260803T033539_049136_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/8/S2B_T48RVU_20260803T034424_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVV_20260803T034424_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.9560213067922, 30.640635895864268],
                        [105.10184921520056, 30.64478777352408],
                        [105.10291358823673, 31.635496614533505],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-08-03T03:49:35.971000Z",
                "s2:datatake_id": "GS2B_20260803T033539_049136_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/8/S2B_T48RVV_20260803T034424_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2A_T48RUU_20260724T035205_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [102.9114072603391, 30.716254813447243],
                        [102.93221485415472, 29.72696011649822],
                        [103.9833337834857, 29.73939040303456],
                        [104.06458326350503, 30.02187743103708],
                        [104.0578192812074, 30.72964115316273],
                        [102.9114072603391, 30.716254813447243],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-24T04:00:07.364000Z",
                "s2:datatake_id": "GS2A_20260724T035211_057902_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UU/2026/7/S2A_T48RUU_20260724T035205_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2A_T48RVU_20260724T035205_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548854327767, 29.73907429798674],
                        [103.98439679735304, 29.742068314419658],
                        [104.26980574763093, 30.73100694511995],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-24T04:00:01.797000Z",
                "s2:datatake_id": "GS2A_20260724T035211_057902_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/7/S2A_T48RVU_20260724T035205_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RUU_20260724T034700_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.63930134918121, 30.725928053687543],
                        [103.38535011067535, 29.732362698115082],
                        [104.06722063067252, 29.738925546570467],
                        [104.0578192812074, 30.72964115316273],
                        [103.63930134918121, 30.725928053687543],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-24T03:49:54.061000Z",
                "s2:datatake_id": "GS2B_20260724T033539_048993_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UU/2026/7/S2B_T48RUU_20260724T034700_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2B_T48RVU_20260724T034700_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96549783025205, 29.73816947188942],
                        [105.10092449783667, 29.742174307399875],
                        [105.10194188171681, 30.733020973424],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-24T03:49:51.066000Z",
                "s2:datatake_id": "GS2B_20260724T033539_048993_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/7/S2B_T48RVU_20260724T034700_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RUU_20260722T035831_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [102.9114072603391, 30.716254813447243],
                        [102.93221485407827, 29.726960120225073],
                        [103.97578420765956, 29.739692914812803],
                        [104.06432711092924, 30.049144913798557],
                        [104.0578192812074, 30.72964115316273],
                        [102.9114072603391, 30.716254813447243],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-22T03:59:51.222000Z",
                "s2:datatake_id": "GS2C_20260722T034541_009798_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UU/2026/7/S2C_T48RUU_20260722T035831_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RVU_20260722T035831_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.95507166144824, 30.728854578667512],
                        [103.96548843818897, 29.739084536502883],
                        [104.26165879783588, 30.73096085370875],
                        [103.95507166144824, 30.728854578667512],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-22T03:59:45.575000Z",
                "s2:datatake_id": "GS2C_20260722T034541_009798_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VU/2026/7/S2C_T48RVU_20260722T035831_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RUV_20260722T035831_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [102.89151670731371, 31.618126882240627],
                        [102.91330414359766, 30.62808002494387],
                        [104.0586755835493, 30.641419729767676],
                        [104.04884006979648, 31.631995105161806],
                        [102.89151670731371, 31.618126882240627],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-22T03:59:37.093000Z",
                "s2:datatake_id": "GS2C_20260722T034541_009798_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/UV/2026/7/S2C_T48RUV_20260722T035831_L2A/TCI.tif"
                }
            },
        },
        {
            "type": "Feature",
            "id": "S2C_T48RVV_20260722T035831_L2A",
            "geometry": {
                "coordinates": [
                    [
                        [103.94511365907096, 31.631180211625452],
                        [103.9560116158537, 30.641538125034256],
                        [104.23635275830435, 30.643667013686862],
                        [104.52667614885308, 31.634660738593194],
                        [103.94511365907096, 31.631180211625452],
                    ]
                ],
                "type": "Polygon",
            },
            "properties": {
                "datetime": "2026-07-22T03:59:33.072000Z",
                "s2:datatake_id": "GS2C_20260722T034541_009798_N05.12",
            },
            "assets": {
                "visual": {
                    "href": "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/sentinel-2-c1-l2a/48/R/VV/2026/7/S2C_T48RVV_20260722T035831_L2A/TCI.tif"
                }
            },
        },
    ],
}
"""The scenes under 10% cloud that touch Chengdu's footprint, from 20 Oct back to 22 Jul 2026.

Four tiles meet there. Earth Search gave 72 for the year; the older ones are left out.
"""

# A canvas globe in the mock's style instead of CesiumJS

The Orbit Tracking globe was first built with CesiumJS, serving Cesium's own Natural Earth II imagery. In use it lagged and looked poor, and it was nothing like the signed-off design mock. It also added about 23 MB of assets to the web app. We now draw the globe the way the mock does: d3's orthographic projection on a 2D canvas.

The globe has a gradient ocean sphere, an atmosphere glow, a graticule, the world-atlas 110 m land outline, scan lines and a rim light. The land data is bundled with the app, so the globe still works offline with no third-party account. It redraws only when the spacecraft moves or the operator drags, zooms or resizes.

## Considered Options

- **Keep Cesium and restyle it:** still a large dependency, and it would never match the mock.
- **Keep Cesium as it was:** real imagery and true 3D, but it was the cause of the lag and the look the operator rejected.

## Consequences

- The design brief's "real CesiumJS 3D globe with real imagery" change from the mock is withdrawn. The globe matches the mock, and its colours come from the mock's drawing code.
- Later layers (ground track, footprint, day/night, stations, orbit ring) are drawn with d3-geo, as the mock already does.
- There is no satellite imagery and no terrain. The globe shows land outlines only, which is enough for an operations console.
- The spacecraft's exact position is shown in the mock's orbit card, bottom left, which is always visible, instead of a card that opens on hover.

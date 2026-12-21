# Three.js for the spacecraft, beside the canvas globe

Commanding shows the spacecraft in 3D over the Earth: measured in contact, expected out of it, and with a dashed outline of what the chosen Command would do. We draw it with Three.js. The Orbit Tracking globe stays as it is, d3-geo on a 2D canvas (ADR 0004).

The two pictures answer different questions. The globe is a map: it shows where on the ground the spacecraft is, and flat outlines are enough. The 3D view shows which way a body points. That needs light from the Sun's side, faces that hide each other, and a camera that goes round it. d3-geo projects points on a sphere, so it can do none of these.

The spacecraft is built in code from its model's figures: its size, its arrays' width and length, and whether it carries an imager. The Earth is the world-atlas map the app already ships, at 50 m. There is no model file and no photo of a spacecraft. Real pictures of the ground, from NASA, show in one place only: through the imager, on the Attitude screen.

## Considered Options

- **Move the globe to Three.js too:** one engine instead of two. The globe is signed off, tested and light, and it would gain nothing an Operator could use.
- **Draw the spacecraft on the 2D canvas:** no new dependency. Hidden faces, light and shadow would have to be written by hand, and kept right for four models.
- **CesiumJS:** it draws both. It was dropped once for its lag and its 23 MB (ADR 0004).
- **A finished 3D model file:** better looking close up. EnduroSat publishes none with a licence to reuse, and each of the four models would need its own.

## Consequences

- Three.js, the map and the drawing code are a part of the app of their own, about 400 KB compressed. It loads only when a view opens, so the other screens don't grow.
- A browser without WebGL 2 can't draw the view. Its words, the numbers and every Command work without it, and a test holds that.
- What the picture shows is decided in a plain function with no drawing in it. That is where the tests are. The drawing itself is checked in a real browser.
- Three.js never frees what it is no longer shown. Whoever changes the spacecraft must release the last one's shapes and textures.
- The coastlines exist in two resolutions, 110 m for the globe and 50 m for the view. Both come from one package.

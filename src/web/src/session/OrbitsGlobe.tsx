import { useEffect, useRef, useState } from "react";

import { drawGlobe, drawStars } from "../orbit/globe/drawGlobe";
import { sharpCanvas } from "../orbit/globe/sharpCanvas";
import { simulatedScene } from "./simulatedOrbits";

/** The highest orbit reaches 1.2 Earth radii, so this keeps every one inside the picture. */
const RADIUS_OF_SIDE = 0.4;
/** A spacecraft moves half a pixel in this time; drawing more often would show nothing more. */
const DRAW_EVERY_MS = 33;

/**
 * Orbit Tracking's globe on the sign-in page: four made-up spacecraft on their orbits,
 * and the Earth turning slowly. It can't be turned or zoomed. It is decoration, so a screen reader
 * skips it, and it holds still for anyone who asks for less motion.
 */
export function OrbitsGlobe() {
  const container = useRef<HTMLDivElement>(null);
  const stars = useRef<HTMLCanvasElement>(null);
  const globe = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  // When it opened, kept through a resize so nothing jumps.
  const openedMs = useRef<number | null>(null);

  useEffect(() => {
    if (!container.current) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!stars.current || !globe.current || size.width === 0) return undefined;
    const sky = sharpCanvas(stars.current, size.width, size.height);
    if (sky) drawStars(sky, size.width, size.height);
    const context = sharpCanvas(globe.current, size.width, size.height);
    if (!context) return undefined;
    const draw = (elapsedS: number) => {
      const { facing, scene } = simulatedScene(elapsedS);
      const view = {
        centreX: size.width / 2,
        centreY: size.height / 2,
        radius: Math.min(size.width, size.height) * RADIUS_OF_SIDE,
        centreLongitude: facing.longitudeDeg,
        centreLatitude: facing.latitudeDeg,
      };
      drawGlobe(context, size, view, scene);
    };

    const lessMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    let drawnMs = Number.NEGATIVE_INFINITY;
    const step = (nowMs: number) => {
      openedMs.current ??= nowMs;
      if (nowMs - drawnMs >= DRAW_EVERY_MS) {
        drawnMs = nowMs;
        draw((nowMs - openedMs.current) / 1000);
      }
      frame = requestAnimationFrame(step);
    };
    const start = () => {
      cancelAnimationFrame(frame);
      if (lessMotion.matches) draw(0);
      else frame = requestAnimationFrame(step);
    };
    start();
    lessMotion.addEventListener("change", start);
    return () => {
      cancelAnimationFrame(frame);
      lessMotion.removeEventListener("change", start);
    };
  }, [size]);

  return (
    <div ref={container} className="sign-in-globe" aria-hidden="true">
      <canvas ref={stars} />
      <canvas ref={globe} />
    </div>
  );
}

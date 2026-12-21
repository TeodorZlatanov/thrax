import { type KeyboardEvent, type PointerEvent, type RefObject, useEffect, useRef } from "react";

import type { CameraName } from "./cameras";
import { knowledgeOf } from "./decidePicture";
import type { GroundState } from "./scene/groundPictures";
import type { SpacecraftScene } from "./scene/SpacecraftScene";
import type { Drawing } from "./useDrawing";
import type { SpacecraftPictureView } from "./useSpacecraftPicture";
import "./SceneCanvas.css";

const KEY_TURN_DEG = 6;

type SceneCanvasProps = {
  view: SpacecraftPictureView;
  drawing: Drawing;
  onDrawing: (drawing: Drawing) => void;
  camera: CameraName;
  /** A small canvas elsewhere on the screen that shows the scene from another camera. */
  small?: { canvas: RefObject<HTMLCanvasElement | null>; camera: CameraName };
  /** How far above the middle the spacecraft stands, as a share of the height. */
  lift: number;
  /** Another try after the last one stopped: focus goes to it from the button that is gone. */
  takesFocus: boolean;
  /** How the ground stands under the Imager camera; keep it the same from one render to the next. */
  onGround?: (state: GroundState) => void;
};

const ignore = () => {};
const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * The 3D scene, filling its parent, with its words above it. Its code loads only with it. Give it
 * a new key to try again after it stopped: a lost graphics context can't be drawn on twice.
 */
export function SceneCanvas({
  view,
  drawing,
  onDrawing,
  camera,
  small,
  lift,
  takesFocus,
  onGround = ignore,
}: SceneCanvasProps) {
  const { frame, mapLoaded, picture, over, shape } = view;
  const canvas = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const scene = useRef<SpacecraftScene>(null);
  useEffect(() => {
    let closed = false;
    let stopWatching = () => {};
    void import("./scene/loadScene").then(
      (module) => {
        mapLoaded(module);
        if (closed || !canvas.current || !overlay.current) return;
        try {
          scene.current = new module.SpacecraftScene(
            canvas.current,
            overlay.current,
            module.EARTH,
            frame,
            {
              still: reducedMotion(),
              onStopped: () => onDrawing("stopped"),
              onResumed: () => onDrawing("drawn"),
              onGround,
            },
          );
        } catch (error) {
          // Without WebGL 2 the words say so, and the rest of the screen works. Anything else that
          // stops the scene being built looks the same from outside, so it is logged.
          console.error("The 3D view can't be drawn", error);
          onDrawing("unsupported");
          return;
        }
        stopWatching = drawWhileSeen(canvas.current, scene.current);
        onDrawing("drawn");
      },
      () => onDrawing("stopped"),
    );
    return () => {
      closed = true;
      stopWatching();
      scene.current?.dispose();
      scene.current = null;
    };
  }, [frame, mapLoaded, onDrawing, onGround]);

  const shapeKey = shape && `${shape.model} ${shape.hasImager}`;
  const shapeNow = useRef(shape);
  useEffect(() => {
    shapeNow.current = shape;
  }, [shape]);
  useEffect(() => {
    if (drawing === "drawn" && shapeKey && shapeNow.current) scene.current?.show(shapeNow.current);
  }, [drawing, shapeKey]);

  const smallCanvas = small?.canvas;
  const smallCamera = small?.camera;
  useEffect(() => {
    if (drawing !== "drawn") return;
    const element = smallCanvas?.current;
    scene.current?.look(
      { camera, lift },
      element && smallCamera ? { element, camera: smallCamera } : null,
    );
  }, [drawing, camera, lift, smallCanvas, smallCamera]);

  useEffect(() => {
    if (takesFocus) canvas.current?.focus();
  }, [takesFocus]);

  const turns = camera === "around";
  // The wheel would scroll the page: React's own listener can't stop that.
  useEffect(() => {
    const element = canvas.current;
    if (!element || !turns) return;
    const zoom = (event: WheelEvent) => {
      // The browser's own zoom, and its scroll sideways.
      if (event.ctrlKey || event.metaKey || event.shiftKey) return;
      event.preventDefault();
      scene.current?.zoomBy(Math.exp(event.deltaY * 0.001));
    };
    element.addEventListener("wheel", zoom, { passive: false });
    return () => element.removeEventListener("wheel", zoom);
  }, [turns]);
  const dragged = useRef<{ x: number; y: number } | null>(null);
  const drag = (event: PointerEvent) => {
    if (!dragged.current) return;
    scene.current?.turnCamera(
      (dragged.current.x - event.clientX) * 0.35,
      (event.clientY - dragged.current.y) * 0.3,
    );
    dragged.current = { x: event.clientX, y: event.clientY };
  };
  const press = (event: KeyboardEvent) => {
    // Ctrl + is the browser's zoom, and Alt with an arrow goes back.
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const act = {
      ArrowLeft: () => scene.current?.turnCamera(-KEY_TURN_DEG, 0),
      ArrowRight: () => scene.current?.turnCamera(KEY_TURN_DEG, 0),
      ArrowUp: () => scene.current?.turnCamera(0, KEY_TURN_DEG),
      ArrowDown: () => scene.current?.turnCamera(0, -KEY_TURN_DEG),
      "+": () => scene.current?.zoomBy(0.9),
      "=": () => scene.current?.zoomBy(0.9),
      "-": () => scene.current?.zoomBy(1.1),
      Home: () => scene.current?.resetCamera(),
    }[event.key];
    if (!act || !turns) return;
    event.preventDefault();
    act();
  };

  return (
    <>
      <canvas
        ref={canvas}
        className={turns ? "spacecraft-scene turns" : "spacecraft-scene"}
        role="img"
        tabIndex={0}
        aria-label={[picture?.headline, knowledgeOf(picture), over?.text]
          .filter(Boolean)
          .join(". ")}
        onPointerDown={(event) => {
          if (!turns) return;
          dragged.current = { x: event.clientX, y: event.clientY };
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={drag}
        onPointerUp={() => {
          dragged.current = null;
        }}
        onKeyDown={press}
      />
      <canvas ref={overlay} className="spacecraft-labels" aria-hidden="true" />
    </>
  );
}

/** Draw only while the view is on the screen and the tab is the one being looked at. */
function drawWhileSeen(element: HTMLElement, scene: SpacecraftScene): () => void {
  let onScreen = true;
  const decide = () => {
    if (onScreen && document.visibilityState === "visible") scene.start();
    else scene.stop();
  };
  const watcher = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    decide();
  });
  watcher.observe(element);
  document.addEventListener("visibilitychange", decide);
  decide();
  return () => {
    watcher.disconnect();
    document.removeEventListener("visibilitychange", decide);
  };
}

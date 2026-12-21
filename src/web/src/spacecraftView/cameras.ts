/** Where the spacecraft is seen from, or what is seen from it. */
export type CameraName = "around" | "from-the-sun" | "imager";

/** Every camera's height of view. */
export const CAMERA_HEIGHT_DEG = 30;

/** Every camera there is, in the order they are offered. */
export const CAMERAS: readonly { name: CameraName; label: string }[] = [
  { name: "around", label: "Around" },
  { name: "from-the-sun", label: "From the Sun" },
  { name: "imager", label: "Imager" },
];

/** The cameras a spacecraft offers; one without an imager has nothing to look through. */
export function camerasOf({ hasImager }: { hasImager: boolean }) {
  return CAMERAS.filter(({ name }) => hasImager || name !== "imager");
}

/** What the small picture shows beside `camera`. */
export function besides(camera: CameraName): (typeof CAMERAS)[number] {
  return CAMERAS[camera === "around" ? 1 : 0];
}

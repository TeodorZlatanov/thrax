import { type CameraName, CAMERAS } from "../spacecraftView/cameras";

const STORAGE_KEY = "thrax.attitude.camera";

/** The camera this browser last chose; Around on a first visit. */
export function readCameraPreference(): CameraName {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return CAMERAS.find((camera) => camera.name === saved)?.name ?? "around";
  } catch {
    // Storage can be blocked or unavailable; the default applies then.
    return "around";
  }
}

/** Remember the choice for the next visit; a storage failure only loses the memory. */
export function saveCameraPreference(camera: CameraName): void {
  try {
    localStorage.setItem(STORAGE_KEY, camera);
  } catch {
    // Not remembering the choice is harmless; the camera still changes for this visit.
  }
}

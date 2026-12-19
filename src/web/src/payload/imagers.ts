import type { SpacecraftModel } from "../mission/fleetApi";

/** The figures of a spacecraft model's imager, from its file in src/thrax/spacecraft_model/. */
export type Imager = {
  pixelsAcross: number;
  pixelPitchUm: number;
  focalLengthMm: number;
};

/** Each model's imager: the 3U's Mantis, the 6U's and 8U's MultiScape100, the 16U's 1.5 m one. */
export const IMAGERS: Record<SpacecraftModel, Imager> = {
  "3U": { pixelsAcross: 2000, pixelPitchUm: 5.5, focalLengthMm: 172 },
  "6U": { pixelsAcross: 4096, pixelPitchUm: 5.5, focalLengthMm: 580 },
  "8U": { pixelsAcross: 4096, pixelPitchUm: 5.5, focalLengthMm: 580 },
  "16U": { pixelsAcross: 9333, pixelPitchUm: 3.2, focalLengthMm: 1067 },
};

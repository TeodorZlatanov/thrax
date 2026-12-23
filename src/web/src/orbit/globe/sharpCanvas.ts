/** Size a canvas for the screen's own pixels, and return its context, which draws in CSS pixels. */
export function sharpCanvas(canvas: HTMLCanvasElement, width: number, height: number) {
  // Draw at device resolution, capped at 2x as in the mock, so lines stay crisp.
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  const pixelsWide = Math.round(width * scale);
  const pixelsHigh = Math.round(height * scale);
  // Setting a canvas's size throws its memory away, even when the size is the same.
  if (canvas.width !== pixelsWide) canvas.width = pixelsWide;
  if (canvas.height !== pixelsHigh) canvas.height = pixelsHigh;
  const context = canvas.getContext("2d");
  context?.setTransform(scale, 0, 0, scale, 0, 0);
  return context;
}

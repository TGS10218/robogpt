/** D435i color frame. Overlay math uses this when the <img> has no natural size yet. */
export const STREAM_FRAME_WIDTH = 1280;
export const STREAM_FRAME_HEIGHT = 720;

export interface PixelBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface OverlayPercent {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * object-fit: contain content box inside the element.
 *
 * jsdom reports 0×0 for the <img>; treat that as a unit square so tests can
 * assert normalized percents without layout.
 */
export function letterboxContentBox(
  boxWidth: number,
  boxHeight: number,
  imageWidth: number = STREAM_FRAME_WIDTH,
  imageHeight: number = STREAM_FRAME_HEIGHT,
): PixelBox {
  if (boxWidth <= 0 || boxHeight <= 0 || imageWidth <= 0 || imageHeight <= 0) {
    return { left: 0, top: 0, width: 1, height: 1 };
  }
  const scale = Math.min(boxWidth / imageWidth, boxHeight / imageHeight);
  const width = imageWidth * scale;
  const height = imageHeight * scale;
  return {
    left: (boxWidth - width) / 2,
    top: (boxHeight - height) / 2,
    width,
    height,
  };
}

/** Map a top-left normalized xywh box onto the letterboxed content, as % of the element. */
export function detectionToOverlayPercent(
  detection: { x: number; y: number; width: number; height: number },
  content: PixelBox,
  boxWidth: number,
  boxHeight: number,
): OverlayPercent {
  const frameWidth = boxWidth <= 0 ? 1 : boxWidth;
  const frameHeight = boxHeight <= 0 ? 1 : boxHeight;
  return {
    left: ((content.left + detection.x * content.width) / frameWidth) * 100,
    top: ((content.top + detection.y * content.height) / frameHeight) * 100,
    width: ((detection.width * content.width) / frameWidth) * 100,
    height: ((detection.height * content.height) / frameHeight) * 100,
  };
}

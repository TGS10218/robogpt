/**
 * 라이브 MJPEG `<img>` 한 장을 브라우저에서 얼린다.
 * `/api/snapshots` 경로는 규격에 없어서 호출하지 않는다.
 */

import type { TelemetryDetection } from "@shared/types";

export interface StreamOverlayBox {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface FrozenStreamFrame {
  dataUrl: string;
  box: StreamOverlayBox | null;
}

export function overlayBoxFromDetections(
  detections: readonly TelemetryDetection[] | undefined,
  emphasisId: string | null,
): StreamOverlayBox | null {
  if (detections == null || detections.length === 0) {
    return null;
  }
  const chosen =
    emphasisId == null
      ? detections[0]
      : (detections.find((item) => item.detection_id === emphasisId) ?? detections[0]);
  if (chosen === undefined) {
    return null;
  }
  return { x: chosen.x, y: chosen.y, width: chosen.width, height: chosen.height };
}

export function captureStreamFrame(
  image: HTMLImageElement | null,
  box: StreamOverlayBox | null = null,
): FrozenStreamFrame | null {
  if (image == null || image.naturalWidth < 1 || image.naturalHeight < 1) {
    return null;
  }
  const canvas = document.createElement("canvas");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  const ctx = canvas.getContext("2d");
  if (ctx == null) {
    return null;
  }
  try {
    ctx.drawImage(image, 0, 0);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.72);
    if (!dataUrl.startsWith("data:image/")) {
      return null;
    }
    return { dataUrl, box };
  } catch {
    return null;
  }
}

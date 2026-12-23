import { describe, expect, it } from "vitest";

import { detectionToOverlayPercent, letterboxContentBox } from "./bboxOverlay";

describe("letterboxContentBox", () => {
  it("maps a 16:9 frame into a wider box with side bars", () => {
    const content = letterboxContentBox(800, 360, 1280, 720);
    expect(content).toEqual({ left: 80, top: 0, width: 640, height: 360 });
    const overlay = detectionToOverlayPercent(
      { x: 0.1, y: 0.2, width: 0.3, height: 0.4 },
      content,
      800,
      360,
    );
    expect(overlay.left).toBeCloseTo(18);
    expect(overlay.top).toBeCloseTo(20);
    expect(overlay.width).toBeCloseTo(24);
    expect(overlay.height).toBeCloseTo(40);
  });
});

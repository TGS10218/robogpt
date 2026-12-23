import { describe, expect, it } from "vitest";

import { overlayBoxFromDetections } from "./streamFrame";
import type { TelemetryDetection } from "@shared/types";

const pen: TelemetryDetection = {
  detection_id: "17.000000005:0",
  label: "pen",
  confidence: 0.9,
  x: 0.2,
  y: 0.3,
  width: 0.1,
  height: 0.2,
  has_position: false,
};

const cup: TelemetryDetection = {
  ...pen,
  detection_id: "17.000000005:1",
  label: "cup",
  x: 0.6,
};

describe("overlayBoxFromDetections", () => {
  it("강조 id 가 있으면 그 상자의 정규화 박스를 쓴다", () => {
    expect(overlayBoxFromDetections([pen, cup], "17.000000005:1")).toEqual({
      x: 0.6,
      y: 0.3,
      width: 0.1,
      height: 0.2,
    });
  });

  it("강조가 없으면 첫 검출을 쓴다", () => {
    expect(overlayBoxFromDetections([pen, cup], null)?.x).toBe(0.2);
  });

  it("검출이 없으면 박스가 없다", () => {
    expect(overlayBoxFromDetections([], null)).toBeNull();
    expect(overlayBoxFromDetections(undefined, null)).toBeNull();
  });
});

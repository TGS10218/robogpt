import { describe, expect, it } from "vitest";

import {
  GEOMETRY_LABEL_PREFIX,
  geometryLabelCount,
  isGeometryLabel,
} from "./geometryDetection";
import type { TelemetryDetections } from "./telemetry";

const frame: TelemetryDetections = {
  header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera" },
  source_model: "synthetic",
  model_version: "test",
  detections: [
    {
      detection_id: "1.0:0",
      label: "hammer",
      confidence: 0.9,
      x: 0.1,
      y: 0.1,
      width: 0.2,
      height: 0.2,
      has_position: false,
    },
    {
      detection_id: "1.0:1",
      label: "geometry:object_1",
      confidence: 1,
      x: 0.4,
      y: 0.4,
      width: 0.2,
      height: 0.2,
      has_position: true,
    },
  ],
};

describe("geometryDetection", () => {
  it("geometry: 접두사만 기하 라벨이다", () => {
    expect(isGeometryLabel("geometry:object_1")).toBe(true);
    expect(isGeometryLabel("geometry:object_2")).toBe(true);
    expect(isGeometryLabel("hammer")).toBe(false);
    expect(GEOMETRY_LABEL_PREFIX).toBe("geometry:");
  });

  it("detections null 은 0건이 아니라 unknown", () => {
    expect(geometryLabelCount(null)).toEqual({ status: "unknown" });
    expect(geometryLabelCount(undefined)).toEqual({ status: "unknown" });
  });

  it("YOLO 와 기하 라벨이 섞여 있으면 기하만 센다", () => {
    expect(geometryLabelCount(frame)).toEqual({ status: "counted", count: 1 });
  });
});

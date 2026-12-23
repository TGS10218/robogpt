import type { TelemetryDetections } from "./telemetry";

/**
 * 비전 기하 클러스터가 Detection.label 에 쓰는 접두사.
 * 새 HTTP 필드가 아니다. `/rokey/detections` 의 기존 `label` 문자열이다.
 */
export const GEOMETRY_LABEL_PREFIX = "geometry:";

export function isGeometryLabel(label: string): boolean {
  return label.startsWith(GEOMETRY_LABEL_PREFIX);
}

export type GeometryLabelCount =
  | { status: "unknown" }
  | { status: "counted"; count: number };

/** `detections == null` 은 0건이 아니라 미관측. */
export function geometryLabelCount(
  detections: TelemetryDetections | null | undefined,
): GeometryLabelCount {
  if (detections == null) {
    return { status: "unknown" };
  }
  return {
    status: "counted",
    count: detections.detections.filter((item) => isGeometryLabel(item.label)).length,
  };
}

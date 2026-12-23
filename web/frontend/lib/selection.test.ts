import { describe, expect, it } from "vitest";

import { captureDetection, NO_SELECTION, reconcileSelection, selectDetection, selectionSummary } from "./selection";
import type { TelemetryDetection, TelemetryDetections } from "./telemetry";

function detection(id: string, label: string): TelemetryDetection {
  return {
    detection_id: id,
    label,
    confidence: 0.9,
    x: 0.1,
    y: 0.1,
    width: 0.2,
    height: 0.2,
    has_position: false,
  };
}

function frame(items: TelemetryDetection[]): TelemetryDetections {
  return { source_model: "427567a671c3+pt", detections: items };
}

const hammerA = detection("1788343985.306379883:0", "hammer");
const hammerB = detection("1788343985.306379883:1", "hammer");

describe("reconcileSelection", () => {
  it("클릭 관측은 다음 프레임이나 같은 ID 재등장으로 대체하지 않는다", () => {
    const captured = captureDetection(hammerA);
    for (const observed of [frame([hammerB]), frame([]), frame([{ ...hammerA, x: 0.9 }]), null]) {
      expect(reconcileSelection(captured, observed)).toBe(captured);
    }
    expect(selectionSummary(captured)).toContain("선택 당시 관측");
  });
  it("같은 id 가 다음 프레임에 있으면 live 를 유지하고 좌표를 갱신한다", () => {
    const moved = { ...hammerA, x: 0.5 };
    const next = reconcileSelection(selectDetection(hammerA), frame([moved]));
    expect(next.status).toBe("live");
    expect(next.status === "live" && next.detection.x).toBe(0.5);
  });

  it("id 가 사라지면 lost 로 바꾼다 — 좌표로 다시 이어붙이지 않는다", () => {
    // detection_id 는 프레임 내 행 주소라 매 프레임 바뀐다(mapper.py:117).
    // 같은 물체가 사실상 같은 자리에 있어도 프런트는 이어붙이지 않는다.
    const nextFrame = frame([detection("1788343985.339713216:0", "hammer")]);
    const next = reconcileSelection(selectDetection(hammerA), nextFrame);
    expect(next.status).toBe("lost");
    expect(next.status === "lost" && next.label).toBe("hammer");
  });

  it("같은 label 이 둘일 때 label 로 되찾지 않는다", () => {
    const next = reconcileSelection(selectDetection(hammerA), frame([hammerB]));
    expect(next.status).toBe("lost");
  });

  it("미관측은 소실이 아니다 — 연결이 끊겨도 선택이 날아가지 않는다", () => {
    const selected = selectDetection(hammerA);
    expect(reconcileSelection(selected, null)).toBe(selected);
    expect(reconcileSelection(selected, undefined)).toBe(selected);
  });

  it("0건으로 관측된 프레임은 소실이다 — 모르는 것과 다르다", () => {
    expect(reconcileSelection(selectDetection(hammerA), frame([])).status).toBe("lost");
  });

  it("lost 상태에서 같은 id 가 돌아오면 live 로 되돌린다", () => {
    const lost = reconcileSelection(selectDetection(hammerA), frame([]));
    expect(reconcileSelection(lost, frame([hammerA])).status).toBe("live");
  });

  it("선택이 없으면 아무것도 하지 않는다", () => {
    expect(reconcileSelection(NO_SELECTION, frame([hammerA]))).toBe(NO_SELECTION);
  });
});

describe("selectionSummary", () => {
  it("상태마다 다른 문구를 준다", () => {
    expect(selectionSummary(NO_SELECTION)).toContain("선택 없음");
    expect(selectionSummary(selectDetection(hammerA))).toContain("hammer");
    const lost = reconcileSelection(selectDetection(hammerA), frame([]));
    expect(selectionSummary(lost)).toContain("놓쳤");
  });
});

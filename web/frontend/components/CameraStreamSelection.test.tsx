import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CameraStream } from "./CameraStream";
import type { TelemetryDetection, TelemetryDetections } from "../lib/telemetry";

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

const hammerA = detection("1788343985.306379883:0", "hammer");
const hammerB = detection("1788343985.306379883:1", "hammer");
const frame: TelemetryDetections = {
  source_model: "427567a671c3+pt",
  detections: [hammerA, hammerB],
};

function renderStream(props: Partial<Parameters<typeof CameraStream>[0]> = {}) {
  return render(
    <CameraStream
      ready
      generation={1}
      onRetry={() => {}}
      detections={frame}
      {...props}
    />,
  );
}

describe("CameraStream 검출 선택", () => {
  it("선택 콜백이 없으면 상자를 버튼으로 만들지 않는다 — 못 누르는 것을 누를 수 있게 보이지 않는다", () => {
    renderStream();
    expect(screen.queryAllByRole("button", { name: /선택/ })).toHaveLength(0);
  });

  it("콜백이 있으면 상자마다 버튼이 생긴다", () => {
    renderStream({ onSelectDetection: vi.fn() });
    expect(screen.getAllByRole("button", { name: "hammer 선택" })).toHaveLength(2);
  });

  it("누르면 label 이 아니라 detection 객체를 그대로 넘긴다", async () => {
    const onSelect = vi.fn();
    renderStream({ onSelectDetection: onSelect });

    await userEvent.click(screen.getAllByRole("button", { name: "hammer 선택" })[1]);

    // 같은 label 이 둘이므로 label 로는 어느 것인지 정할 수 없다.
    expect(onSelect).toHaveBeenCalledWith(hammerB);
  });

  it("키보드로도 고를 수 있다", async () => {
    const onSelect = vi.fn();
    renderStream({ onSelectDetection: onSelect });

    const first = screen.getAllByRole("button", { name: "hammer 선택" })[0];
    first.focus();
    expect(first).toHaveFocus();
    await userEvent.keyboard("{Enter}");

    expect(onSelect).toHaveBeenCalledWith(hammerA);
  });

  it("선택 상태를 색 말고도 알린다 — aria-pressed 와 data-selected", () => {
    renderStream({
      onSelectDetection: vi.fn(),
      selectedDetectionId: hammerB.detection_id,
    });

    const boxes = screen.getAllByRole("button", { name: "hammer 선택" });
    expect(boxes[0]).toHaveAttribute("aria-pressed", "false");
    expect(boxes[1]).toHaveAttribute("aria-pressed", "true");
    expect(boxes[1]).toHaveAttribute("data-selected", "true");
  });

  it("선택한 id 가 사라진 프레임에서는 어떤 상자도 선택으로 표시되지 않는다", () => {
    renderStream({
      onSelectDetection: vi.fn(),
      selectedDetectionId: "1788343985.339713216:0",
    });

    for (const box of screen.getAllByTestId("camera-bbox")) {
      expect(box).toHaveAttribute("data-selected", "false");
    }
  });

  it("실행 대상 id 가 현재 프레임에 있으면 그 상자만 강조한다", () => {
    renderStream({
      onSelectDetection: vi.fn(),
      selectedDetectionId: hammerA.detection_id,
      emphasisDetectionId: hammerB.detection_id,
    });

    const boxes = screen.getAllByTestId("camera-bbox");
    expect(boxes[0]).toHaveAttribute("data-selected", "true");
    expect(boxes[0]).toHaveAttribute("data-emphasis", "false");
    expect(boxes[1]).toHaveAttribute("data-selected", "false");
    expect(boxes[1]).toHaveAttribute("data-emphasis", "true");
  });

  it("실행 대상 id 가 현재 프레임에 없으면 강조하지 않는다 — occupancy 를 짐작하지 않는다", () => {
    renderStream({
      emphasisDetectionId: "1788343985.339713216:0",
    });

    for (const box of screen.getAllByTestId("camera-bbox")) {
      expect(box).toHaveAttribute("data-emphasis", "false");
    }
  });

  it("geometry: 라벨만 기하 상자로 표시하고 YOLO 는 표시하지 않는다", () => {
    const geometry = detection("1788343985.306379883:2", "geometry:object_1");
    render(
      <CameraStream
        ready
        generation={1}
        onRetry={() => {}}
        detections={{
          source_model: "427567a671c3+pt",
          detections: [hammerA, geometry],
        }}
        onSelectDetection={vi.fn()}
      />,
    );
    const boxes = screen.getAllByTestId("camera-bbox");
    expect(boxes[0]).toHaveAttribute("data-geometry", "false");
    expect(boxes[1]).toHaveAttribute("data-geometry", "true");
    expect(boxes[1]).toHaveAccessibleName("geometry:object_1 선택");
  });
});

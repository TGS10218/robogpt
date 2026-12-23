import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GraspTargetPreview, liveIdMatch } from "./GraspTargetPreview";
import type { GraspObservation } from "../types/control";
import type { TelemetryDetections } from "../lib/telemetry";

const frame: TelemetryDetections = {
  header: { stamp: { sec: 17, nanosec: 5 }, frame_id: "camera" },
  source_model: "synthetic",
  model_version: "test",
  detections: [
    {
      detection_id: "17.000000005:0",
      label: "hammer",
      confidence: 0.9,
      x: 0.1,
      y: 0.1,
      width: 0.2,
      height: 0.2,
      has_position: false,
    },
  ],
};

const ready: GraspObservation = {
  status: "ready",
  attempt: 1,
  attempt_budget: 3,
  force_n: 20,
  last_error_code: "",
  last_error_message: "",
  chosen: {
    detection_id: "17.000000005:0",
    label: "hammer",
    strategy: "handle",
    width_m: 0.0325,
    quality: 0.86,
    semantic_part: "handle",
  },
};

describe("liveIdMatch", () => {
  it("id 없으면 none", () => {
    expect(liveIdMatch(null, frame)).toBe("none");
    expect(liveIdMatch("", frame)).toBe("none");
  });

  it("detections null 은 미관측이지 없음이 아니다", () => {
    expect(liveIdMatch("17.000000005:0", null)).toBe("unknown");
  });

  it("현재 프레임에 있으면 present, 없으면 absent", () => {
    expect(liveIdMatch("17.000000005:0", frame)).toBe("present");
    expect(liveIdMatch("18.000000005:0", frame)).toBe("absent");
  });
});

describe("GraspTargetPreview", () => {
  it("대상이 없으면 빈 칸이고 사실을 채우지 않는다", () => {
    render(<GraspTargetPreview />);
    expect(screen.getByTestId("grasp-target-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("grasp-target-facts")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-target-slot")).toHaveAttribute("data-has-image", "false");
    expect(screen.getByTestId("grasp-target-slot")).toHaveTextContent("폭 숫자로 그리지 않습니다");
  });

  it("시작만 했고 chosen 이 없으면 클릭 id 만 두고 개구를 그리지 않는다", () => {
    render(
      <GraspTargetPreview
        pending={{ detectionId: "17.000000005:0", label: "hammer" }}
        detections={frame}
      />,
    );
    expect(screen.queryByTestId("grasp-target-empty")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-target-label")).toHaveTextContent("hammer");
    expect(screen.getByTestId("grasp-target-id")).toHaveTextContent("17.000000005:0");
    expect(screen.getByTestId("grasp-target-waiting")).toHaveTextContent("파지 계획이 아직 없습니다");
    expect(screen.queryByTestId("grasp-target-width")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-target-live")).toHaveAttribute("data-match", "present");
  });

  it("ready 이면 계산한 개구폭만 mm 로 보이고 검출 박스 폭을 쓰지 않는다", () => {
    render(<GraspTargetPreview grasp={ready} detections={frame} />);
    expect(screen.getByTestId("grasp-target-width")).toHaveTextContent("32.5 mm");
    expect(screen.queryByText("200.0 mm")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-target-strategy")).toHaveTextContent("handle");
    expect(screen.getByTestId("grasp-target-quality")).toHaveTextContent("0.86");
    expect(screen.getByTestId("grasp-target-part")).toHaveTextContent("handle");
    expect(screen.getByTestId("grasp-target-live")).toHaveAttribute("data-match", "present");
  });

  it("chosen id 가 다음 프레임에 없으면 강조할 수 없다고 말한다", () => {
    render(
      <GraspTargetPreview
        grasp={ready}
        detections={{
          ...frame,
          detections: [{ ...frame.detections[0], detection_id: "18.000000005:0" }],
        }}
      />,
    );
    expect(screen.getByTestId("grasp-target-live")).toHaveAttribute("data-match", "absent");
    expect(screen.getByTestId("grasp-target-live")).toHaveTextContent("지금 영상에는 없습니다");
  });

  it("img 경로를 만들지 않는다", () => {
    const { container } = render(<GraspTargetPreview grasp={ready} detections={frame} />);
    expect(container.querySelector("img")).toBeNull();
  });
});

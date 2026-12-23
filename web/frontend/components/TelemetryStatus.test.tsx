import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { TelemetryStatus } from "./TelemetryStatus";
import { FakeWebSocket } from "../test/fakeWebSocket";

const runtime = {
  status: "idle" as const,
  task_id: null,
  step: null,
  message: "ready",
  revision: 0,
};

const robot = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 9,
  detail: "",
};

describe("TelemetryStatus observation plane", () => {
  afterEach(() => {
    FakeWebSocket.reset();
  });

  it("marks the telemetry panel as observation, not a sent-command surface", () => {
    render(<TelemetryStatus socketFactory={FakeWebSocket} />);

    const plane = screen.getByTestId("telemetry-plane");
    expect(plane).toHaveClass("observed-plane");
    expect(plane).toHaveTextContent("관측");
    expect(plane).toHaveTextContent("마지막 전송 명령이 아닙니다");
  });

  it("shows 없음 until detections are observed, then cached labels", () => {
    render(<TelemetryStatus socketFactory={FakeWebSocket} />);
    expect(screen.getByTestId("telemetry-detections")).toHaveTextContent("없음");

    act(() => {
      FakeWebSocket.latest().open();
      FakeWebSocket.latest().deliver({
        revision: 1,
        runtime,
        robot,
        detections: null,
      });
    });
    expect(screen.getByTestId("telemetry-detections")).toHaveTextContent("없음");

    act(() => {
      FakeWebSocket.latest().deliver({
        revision: 2,
        runtime,
        robot,
        detections: {
          header: { stamp: { sec: 12, nanosec: 34 }, frame_id: "camera_color_optical_frame" },
          source_model: "yolo26n",
          model_version: "deadbeef0123+onnx",
          detections: [
            {
              detection_id: "12.000000034:0",
              label: "hammer",
              confidence: 0.91,
              x: 0.1,
              y: 0.2,
              width: 0.3,
              height: 0.4,
              has_position: false,
            },
          ],
        },
      });
    });
    expect(screen.getByTestId("telemetry-detections")).toHaveTextContent("yolo26n · 1건 (hammer)");
  });

  it("shows RobotSnapshot fields from telemetry and leaves nulls blank", () => {
    render(<TelemetryStatus socketFactory={FakeWebSocket} />);
    expect(screen.getByTestId("observed-tcp").textContent).toBe("");
    expect(screen.queryByTestId("last-sent-command")).not.toBeInTheDocument();

    act(() => {
      FakeWebSocket.latest().open();
      FakeWebSocket.latest().deliver({
        revision: 1,
        runtime,
        robot,
        detections: null,
      });
    });
    // 운영자 화면 문구는 한국어입니다(enum 원문 대신). 값 자체는 data-* 로 봅니다.
    expect(screen.getByTestId("robot-snapshot-link")).toHaveTextContent("연결됨");
    expect(screen.getByTestId("robot-snapshot-motion")).toHaveTextContent("정지 상태");
    expect(screen.getByTestId("observed-tcp").textContent).toBe("");
    expect(screen.getByTestId("robot-snapshot-joints").textContent).toBe("");
    expect(screen.getByTestId("robot-snapshot-observed-at").textContent).toBe("");

    act(() => {
      FakeWebSocket.latest().deliver({
        revision: 2,
        runtime,
        robot: {
          ...robot,
          tcp_mm_deg: [1, 2, 3, 0, 0, 0],
          joints_deg: [10, 20, 30, 40, 50, 60],
          observed_at: "2026-09-04T04:22:00Z",
        },
        detections: null,
      });
    });
    expect(screen.getByTestId("observed-tcp")).toHaveTextContent("1, 2, 3, 0, 0, 0");
    expect(screen.getByTestId("robot-snapshot-joints")).toHaveTextContent("10, 20, 30, 40, 50, 60");
    expect(screen.getByTestId("robot-snapshot-observed-at")).toHaveTextContent("2026-09-04T04:22:00Z");
    expect(screen.queryByTestId("last-sent-command")).not.toBeInTheDocument();
  });

  it("shows 인증 오류 when the socket closed with policy violation", () => {
    render(
      <TelemetryStatus
        snapshot={{
          state: "error",
          isConnected: false,
          lastRevision: null,
          telemetry: null,
          lastPacketAt: null,
          connectedAt: null,
          authRejected: true,
        }}
      />,
    );
    expect(screen.getByTestId("telemetry-auth-error")).toHaveTextContent("인증 오류");
  });
});

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ObservationLive } from "./ObservationLive";
import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";

const robot: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  robot_state: 1,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 1,
  detail: "",
};

const runtime: RuntimeSnapshot = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 1,
};

describe("ObservationLive", () => {
  it("수신 칸을 관측으로 표시하고 노드 목록이라고 쓰지 않는다", () => {
    render(
      <ObservationLive
        health={{ status: "up" }}
        wsState="connected"
        detections={{
          header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera" },
          source_model: "yolo26n",
          model_version: "test",
          detections: [],
        }}
        robot={robot}
        runtime={runtime}
        hasEnvelope
      />,
    );
    const board = screen.getByTestId("observation-live");
    expect(board).toHaveTextContent("GET /api/bringup");
    expect(screen.getAllByTestId("observation-live-chip")).toHaveLength(15);
    expect(board.querySelector('[data-id="web-api"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="bringup"]')).toHaveAttribute("data-kind", "unread");
    expect(board.querySelector('[data-id="detections"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="onrobot-status"]')).toHaveAttribute("data-kind", "unwired");
    expect(board).toHaveTextContent("yolo26n · 0건");
    expect(board).toHaveTextContent("/onrobot/status");
    expect(screen.queryByRole("button", { name: /브링업/ })).not.toBeInTheDocument();
  });

  it("검출 미관측과 소켓 끊김을 한 색으로 합치지 않는다", () => {
    render(
      <ObservationLive
        health={{ status: "down", detail: "fetch failed" }}
        wsState="disconnected"
        detections={null}
        robot={robot}
        runtime={runtime}
        hasEnvelope
      />,
    );
    expect(screen.getByTestId("observation-live").querySelector('[data-id="web-api"]')).toHaveAttribute(
      "data-kind",
      "down",
    );
    expect(screen.getByTestId("observation-live").querySelector('[data-id="telemetry"]')).toHaveAttribute(
      "data-kind",
      "down",
    );
    expect(screen.getByTestId("observation-live").querySelector('[data-id="detections"]')).toHaveAttribute(
      "data-kind",
      "absent",
    );
  });
});

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Scan3dMapControl } from "./Scan3dMapControl";
import { SCAN_3D_MAP_PATH } from "../lib/scan3dMap";
import type { TelemetryDetections } from "../lib/telemetry";

const geometryFrame: TelemetryDetections = {
  header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera" },
  source_model: "synthetic",
  model_version: "test",
  detections: [
    {
      detection_id: "1.0:0",
      label: "geometry:object_1",
      confidence: 1,
      x: 0.1,
      y: 0.1,
      width: 0.2,
      height: 0.2,
      has_position: true,
    },
    {
      detection_id: "1.0:1",
      label: "geometry:object_2",
      confidence: 1,
      x: 0.4,
      y: 0.1,
      width: 0.2,
      height: 0.2,
      has_position: true,
    },
  ],
};

describe("Scan3dMapControl", () => {
  it("클릭하면 빈 본문으로 지정 경로만 POST 한다", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 202,
      json: async () => ({ task_id: "scan_3d_map:abc" }),
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<Scan3dMapControl operatorToken="test-operator" />);
    await userEvent.click(screen.getByTestId("scan-3d-map-start"));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(fetchMock).toHaveBeenCalledWith(
      SCAN_3D_MAP_PATH,
      expect.objectContaining({
        method: "POST",
        body: "{}",
        headers: expect.objectContaining({ "X-Operator-Token": "test-operator" }),
      }),
    );
    expect(screen.queryByTestId("scan-3d-map-error")).not.toBeInTheDocument();
    expect(screen.queryByText("로봇 순회")).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("scan_unwired 는 code 로 거절을 가른다", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({ ok: false, code: "scan_unwired", message: "3D map scan is not wired" }),
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<Scan3dMapControl operatorToken="test-operator" />);
    await userEvent.click(screen.getByTestId("scan-3d-map-start"));
    expect(await screen.findByTestId("scan-3d-map-error")).toHaveTextContent("scan_unwired");
    expect(screen.queryByText("로봇 순회")).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("detections null 은 기하 0건과 합치지 않는다", () => {
    render(<Scan3dMapControl detections={null} />);
    expect(screen.getByTestId("scan-3d-map-geometry-count")).toHaveAttribute("data-status", "unknown");
    expect(screen.getByTestId("scan-3d-map-geometry-count")).toHaveTextContent("미관측");
    expect(screen.getByTestId("scan-3d-map-geometry-count")).not.toHaveTextContent("0건");
  });

  it("geometry: 라벨 건수를 센다", () => {
    render(<Scan3dMapControl detections={geometryFrame} />);
    expect(screen.getByTestId("scan-3d-map-geometry-count")).toHaveTextContent("기하 라벨 2건");
  });
});

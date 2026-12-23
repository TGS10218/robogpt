import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { CameraStream } from "./CameraStream";
import { streamPath } from "../lib/stream";
import type { TelemetryDetections } from "../lib/telemetry";

function envelope(detections: TelemetryDetections["detections"]): TelemetryDetections {
  return {
    header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
    source_model: "yolo26n",
    model_version: "deadbeef0123+onnx",
    detections,
  };
}

describe("CameraStream", () => {
  it("does not mount an image before the stream cookie exists", () => {
    render(<CameraStream ready={false} generation={0} onRetry={() => undefined} />);
    expect(screen.getByTestId("camera-stream-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("camera-stream")).not.toBeInTheDocument();
  });

  it("uses the allowlisted slug with no query string", () => {
    render(<CameraStream ready generation={1} onRetry={() => undefined} />);
    const image = screen.getByTestId("camera-stream");
    expect(image).toHaveAttribute("src", streamPath());
    expect(image.getAttribute("src")).not.toContain("?");
  });

  it("shows an error when the image fails to load and retry remounts it", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    const { rerender } = render(<CameraStream ready generation={1} onRetry={onRetry} />);
    fireEvent.error(screen.getByTestId("camera-stream"));
    expect(await screen.findByTestId("camera-stream-error")).toBeInTheDocument();
    expect(screen.queryByTestId("camera-stream")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "세션 재발급" }));
    expect(onRetry).toHaveBeenCalledTimes(1);

    rerender(<CameraStream ready generation={2} onRetry={onRetry} />);
    expect(screen.getByTestId("camera-stream")).toBeInTheDocument();
    expect(screen.queryByTestId("camera-stream-error")).not.toBeInTheDocument();
  });

  it("shows 미관측 and no bbox when detections are null", () => {
    render(
      <CameraStream ready generation={1} onRetry={() => undefined} detections={null} />,
    );
    expect(screen.getByTestId("camera-detections-status")).toHaveTextContent(
      "미관측 · 상자는 스트림이 아니라 관측 소켓",
    );
    expect(screen.queryByTestId("camera-bbox")).not.toBeInTheDocument();
  });

  it("says the socket is down when WS is not connected and detections are null", () => {
    render(
      <CameraStream
        ready
        generation={1}
        onRetry={() => undefined}
        detections={null}
        wsState="disconnected"
      />,
    );
    expect(screen.getByTestId("camera-detections-status")).toHaveTextContent("소켓이 끊김");
    expect(screen.queryByTestId("camera-bbox")).not.toBeInTheDocument();
  });

  it("shows 0건 and no bbox when the model observed an empty array", () => {
    render(
      <CameraStream
        ready
        generation={1}
        onRetry={() => undefined}
        detections={envelope([])}
      />,
    );
    expect(screen.getByTestId("camera-detections-status")).toHaveTextContent("yolo26n · 0건");
    expect(screen.getByTestId("camera-detections-status")).not.toHaveTextContent("미관측");
    expect(screen.queryByTestId("camera-bbox")).not.toBeInTheDocument();
  });

  it("draws a letterboxed bbox when has_position is false", () => {
    render(
      <CameraStream
        ready
        generation={1}
        onRetry={() => undefined}
        detections={envelope([
          {
            detection_id: "1.0:0",
            label: "hammer",
            confidence: 0.91,
            x: 0.1,
            y: 0.2,
            width: 0.3,
            height: 0.4,
            has_position: false,
          },
        ])}
      />,
    );
    const box = screen.getByTestId("camera-bbox");
    expect(box).toHaveAttribute("data-has-position", "false");
    expect(box).toHaveTextContent("hammer");
    expect(box).toHaveStyle({ left: "10%", top: "20%", width: "30%", height: "40%" });
    expect(screen.getByTestId("camera-detections-status")).toHaveTextContent("yolo26n · 1건");
  });
});

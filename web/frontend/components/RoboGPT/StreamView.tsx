import type { MutableRefObject } from "react";

import { EmergencyStopButton } from "../EmergencyStopButton";
import { CameraStream } from "../CameraStream";
import { useStreamSession } from "../../hooks/useStreamSession";
import { detectionOverlayStatus, type TelemetryConnectionState, type TelemetryDetections } from "../../lib/telemetry";
import type { RobotSnapshot, RuntimeSnapshot } from "../../types/control";

const LINK_TEXT: Record<string, string> = {
  connected: "연결됨",
  disconnected: "끊김",
  stale: "지연",
  error: "오류",
};

const RUNTIME_TEXT: Record<string, string> = {
  idle: "대기",
  running: "실행 중",
  stopping: "중지 중",
  failed: "실패",
};

interface StreamViewProps {
  operatorToken: string;
  detections?: TelemetryDetections | null;
  wsState?: TelemetryConnectionState;
  robot?: RobotSnapshot | null;
  runtime?: RuntimeSnapshot | null;
  lastRevision?: number | null;
  emphasisDetectionId?: string | null;
  frameRef?: MutableRefObject<HTMLImageElement | null>;
}

export function StreamView({
  operatorToken,
  detections,
  wsState,
  robot,
  runtime = null,
  lastRevision,
  emphasisDetectionId = null,
  frameRef,
}: StreamViewProps) {
  const stream = useStreamSession(operatorToken);
  const link = robot?.link;
  const revision = lastRevision ?? robot?.revision;
  const runtimeLabel = runtime == null ? null : (RUNTIME_TEXT[runtime.status] ?? runtime.status);
  const detail = robot?.detail?.trim() ?? "";

  return (
    <section className="gpt-stream" data-testid="gpt-stream" aria-labelledby="gpt-stream-heading">
      <div className="gpt-stream-toolbar">
        <h2 id="gpt-stream-heading">실시간 관측</h2>
        <p
          className="gpt-stream-badge"
          data-testid="gpt-robot-link"
          data-link={link ?? ""}
          title={detail === "" ? undefined : detail}
        >
          {link == null ? "링크 미관측" : (LINK_TEXT[link] ?? link)}
          {runtimeLabel != null ? ` · ${runtimeLabel}` : ""}
          {revision != null ? ` · ${revision}` : ""}
        </p>
        <p className="gpt-stream-badge" data-testid="gpt-detection-count">
          {detectionOverlayStatus(detections, wsState)}
        </p>
        <EmergencyStopButton operatorToken={operatorToken} compact testId="robogpt-emergency-stop" />
      </div>
      <CameraStream
        ready={stream.ready}
        generation={stream.generation}
        onRetry={stream.retry}
        detections={detections}
        wsState={wsState}
        emphasisDetectionId={emphasisDetectionId}
        frameRef={frameRef}
      />
    </section>
  );
}

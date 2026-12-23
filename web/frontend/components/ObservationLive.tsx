import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";
import {
  observationLiveRows,
  type HealthProbe,
  type ObservationLiveKind,
} from "../lib/observationLive";
import type { BringupProbe } from "../lib/bringup";
import type { TelemetryConnectionState, TelemetryDetections } from "../lib/telemetry";

const KIND_TEXT: Record<ObservationLiveKind, string> = {
  up: "수신",
  down: "끊김",
  stale: "지연",
  absent: "미관측",
  unread: "확인 전",
  unwired: "웹 못 봄",
};

interface ObservationLiveProps {
  health: HealthProbe;
  bringup?: BringupProbe;
  wsState: TelemetryConnectionState;
  detections: TelemetryDetections | null | undefined;
  robot: RobotSnapshot | null | undefined;
  runtime: RuntimeSnapshot | null | undefined;
  hasEnvelope: boolean;
}

export function ObservationLive({
  health,
  bringup,
  wsState,
  detections,
  robot,
  runtime,
  hasEnvelope,
}: ObservationLiveProps) {
  const rows = observationLiveRows({
    health,
    bringup,
    wsState,
    detections,
    robot,
    runtime,
    hasEnvelope,
  });

  return (
    <section
      className="observation-live"
      data-testid="observation-live"
      aria-labelledby="observation-live-heading"
    >
      <h2 id="observation-live-heading" className="observation-live-heading">
        관측 생존
      </h2>
      <p className="muted">
        ros2 topic 발행자·Hz 가 아닙니다. 웹 DTO 가 있는 칸만 살아 움직입니다.
        브링업은 GET /api/bringup 입니다. /onrobot/status 는 웹이 못 봅니다.
      </p>
      <ul className="observation-live-list">
        {rows.map((row) => (
          <li
            key={row.id}
            className="observation-live-chip"
            data-testid="observation-live-chip"
            data-id={row.id}
            data-kind={row.kind}
            title={`${row.source} · ${row.detail}`}
          >
            <span className="observation-live-label">{row.label}</span>
            <span className="observation-live-kind">{KIND_TEXT[row.kind]}</span>
            <span className="observation-live-detail">{row.detail}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

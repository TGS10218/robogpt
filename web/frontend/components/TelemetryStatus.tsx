import { useTelemetry, type UseTelemetryResult, type WebSocketFactory } from "../hooks/useTelemetry";
import { formatObservedDetections } from "../lib/telemetry";
import type { StalenessThresholds } from "../lib/staleness";
import { RobotSnapshotPanel } from "./RobotSnapshotPanel";

interface TelemetryStatusProps {
  socketFactory?: WebSocketFactory;
  snapshot?: UseTelemetryResult;
  now?: number;
  thresholds?: StalenessThresholds | null;
}

/** WebSocket 연결 상태. 재연결 중인지 운영자가 알 수 있어야 합니다. */
const CONNECTION_TEXT: Record<string, string> = {
  connecting: "연결 중 (재시도)",
  connected: "연결됨",
  disconnected: "끊김 — 오프라인",
  error: "연결 오류",
};

/** 런타임 상태. `stopping` 과 `failed` 를 성공과 같은 칸에 두지 않습니다. */
const RUNTIME_TEXT: Record<string, string> = {
  idle: "대기",
  running: "실행 중",
  stopping: "중지 중",
  failed: "실패",
};

function label(table: Record<string, string>, value: string | undefined): string {
  if (value === undefined) {
    return "";
  }
  return table[value] ?? value;
}

export function TelemetryStatus({
  socketFactory,
  snapshot,
  now,
  thresholds,
}: TelemetryStatusProps) {
  const hooked = useTelemetry({
    socketFactory,
    enabled: snapshot === undefined,
  });
  const { state, isConnected, lastRevision, telemetry } = snapshot ?? hooked;
  const runtime = telemetry?.runtime;
  const offline = state !== "connected";

  return (
    <section
      className="panel observed-plane"
      aria-labelledby="telemetry-heading"
      data-testid="telemetry-plane"
      data-offline={offline ? "true" : "false"}
    >
      <p className="plane-kicker">관측</p>
      <h2 id="telemetry-heading">텔레메트리</h2>
      <p className="muted">WebSocket이 밀어 주는 관측 스냅샷입니다. 마지막 전송 명령이 아닙니다.</p>

      {(snapshot ?? hooked).authRejected ? (
        <p className="banner banner-warn" role="alert" data-testid="telemetry-auth-error">
          인증 오류
        </p>
      ) : null}

      {offline ? (
        <p className="banner banner-warn" role="status" data-testid="telemetry-offline">
          실시간 관측이 끊겼습니다. 아래 값은 <strong>마지막으로 받은 것</strong>이며 지금 상태가
          아닐 수 있습니다.
        </p>
      ) : null}

      <dl className="facts">
        <div>
          <dt>연결</dt>
          <dd data-testid="telemetry-state" data-state={state}>
            {label(CONNECTION_TEXT, state)}
          </dd>
        </div>
        <div>
          <dt>수신 revision</dt>
          <dd data-testid="telemetry-revision">{lastRevision ?? ""}</dd>
        </div>
        <div>
          <dt>런타임</dt>
          <dd data-testid="telemetry-runtime-status" data-status={runtime?.status ?? ""}>
            {label(RUNTIME_TEXT, runtime?.status)}
          </dd>
        </div>
        <div>
          <dt>현재 단계</dt>
          <dd data-testid="telemetry-runtime-step">{formatStep(runtime?.step, runtime?.message)}</dd>
        </div>
        <div>
          <dt>작업 id</dt>
          <dd data-testid="telemetry-task-id">{runtime?.task_id ?? ""}</dd>
        </div>
        <div>
          <dt>검출</dt>
          <dd data-testid="telemetry-detections">
            {formatObservedDetections(telemetry?.detections)}
          </dd>
        </div>
      </dl>
      <RobotSnapshotPanel
        snapshot={telemetry?.robot}
        now={now}
        thresholds={thresholds}
        source="WebSocket 푸시"
      />
      {/* isConnected 는 개발자용 값이라 화면에서 뺐습니다. 필요한 곳은 data-state 로 봅니다. */}
      <span hidden data-testid="telemetry-connected">{isConnected ? "true" : "false"}</span>
    </section>
  );
}

/**
 * 진행 단계는 새 채널 없이 `RuntimeSnapshot` 의 `step`·`message` 로 옵니다
 * (ADR 0004 결정 5). 둘 다 없으면 비웁니다 — 없는 단계를 지어내지 않습니다.
 */
function formatStep(step: number | null | undefined, message: string | undefined): string {
  const name = message !== undefined && message !== "" ? message : "";
  if (step == null) {
    return name;
  }
  return name === "" ? `${step}단계` : `${step}단계 · ${name}`;
}

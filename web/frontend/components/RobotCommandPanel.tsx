import { cloneElement, FormEvent, isValidElement, useCallback, useEffect, useRef, useState, type ReactElement, type ReactNode } from "react";

import { apiRequest, ApiError } from "../lib/api";
import { enabledCommands, isCommandEnabled, ROBOT_COMMAND_ALLOWLIST } from "../lib/commandGate";
import {
  acknowledgedAfterObservation,
  anyTeaching,
  teachingBlocksMotion,
} from "../lib/teachingGate";
import {
  TELEMETRY_DELAY_WARNING,
  type TelemetryConnectionState,
  type TelemetryDetection,
  type TelemetryDetections,
} from "../lib/telemetry";
import type {
  JogAxis,
  RobotCommandKind,
  RobotCommandResponse,
  RobotSnapshot,
  RuntimeSnapshot,
  StreamSessionResponse,
} from "../types/control";
import { JOG_AXES } from "../types/control";
import { CameraStream } from "./CameraStream";
import { ErrorBanner } from "./ErrorBanner";
import { RobotSnapshotPanel } from "./RobotSnapshotPanel";
import { TeachingAlarm } from "./TeachingAlarm";
import { Toast } from "./Toast";

function parseJogAxis(value: string): JogAxis {
  for (const axis of JOG_AXES) {
    if (axis === value) {
      return axis;
    }
  }
  return "x";
}

interface RobotCommandPanelProps {
  operatorToken: string;
  viewToken: string;
  detections?: TelemetryDetections | null;
  /** 페이지가 들고 있는 선택 상태. CameraStream 으로 그대로 넘깁니다. */
  selectedDetectionId?: string | null;
  /** 잡기 실행 대상. 현재 프레임에 있을 때만 영상 상자를 강조합니다. */
  emphasisDetectionId?: string | null;
  onSelectDetection?: (detection: TelemetryDetection) => void;
  /** 카메라 아래 칸. 라이브 스트림과 칸을 나눈다. */
  graspPreview?: ReactNode;
  taskPanel?: ReactNode;
  /**
   * WebSocket 푸시본. REST 폴링본(`observed`)과 별개입니다. 둘 중 하나가
   * TEACHING 이면 알람이 열립니다 — 더 늦은 쪽을 기다리지 않습니다.
   */
  liveRobot?: RobotSnapshot | null;
  /** WS link stale or packet gap. Locks home/jog/stop; keeps emergency_stop. */
  telemetryStale?: boolean;
  /** Socket state. REST `link=connected` must not unlock motion while this is not connected. */
  wsState?: TelemetryConnectionState;
}

interface CommandFormState {
  axis: JogAxis;
  distance: number;
  speedRatio: number;
}

const INITIAL_FORM: CommandFormState = {
  axis: "x",
  distance: 1,
  speedRatio: 0.2,
};

export function RobotCommandPanel({
  operatorToken,
  viewToken,
  detections,
  selectedDetectionId,
  emphasisDetectionId,
  onSelectDetection,
  graspPreview,
  taskPanel,
  liveRobot = null,
  telemetryStale = false,
  wsState,
}: RobotCommandPanelProps) {
  const [observed, setObserved] = useState<RobotSnapshot | null>(null);
  const [runtime, setRuntime] = useState<RuntimeSnapshot | null>(null);
  const [form, setForm] = useState<CommandFormState>(INITIAL_FORM);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [lastSent, setLastSent] = useState<{ commandId: string; kind: RobotCommandKind } | null>(
    null,
  );
  const [toast, setToast] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  // stop / emergency_stop may go out while a home/jog request is still in flight
  // (commandGate), so `sending` clears only when the last in-flight request returns.
  const inFlight = useRef(0);
  const [conflictLock, setConflictLock] = useState(false);
  const [streamReady, setStreamReady] = useState(false);
  const [streamGeneration, setStreamGeneration] = useState(0);
  const [snapshotsReady, setSnapshotsReady] = useState(false);
  const [teachingAck, setTeachingAck] = useState(false);

  const teachingActive = anyTeaching(observed, liveRobot);
  const teachingAcknowledged = acknowledgedAfterObservation(teachingActive, teachingAck);
  const teachingUnacked = teachingBlocksMotion(teachingActive, teachingAcknowledged);
  const motionRobot = liveRobot ?? observed;

  useEffect(() => {
    if (!teachingActive) {
      setTeachingAck(false);
    }
  }, [teachingActive]);

  const refreshState = useCallback(async () => {
    setError(null);
    try {
      const [snapshot, nextRuntime] = await Promise.all([
        apiRequest<RobotSnapshot>("/api/robot", { viewToken }),
        apiRequest<RuntimeSnapshot>("/api/runtime", { viewToken }),
      ]);
      setObserved(snapshot);
      setRuntime(nextRuntime);
      setSnapshotsReady(true);
      setConflictLock(false);
    } catch (caught) {
      setObserved(null);
      setRuntime(null);
      setSnapshotsReady(false);
      setError(
        caught instanceof ApiError
          ? caught.message
          : "관측 상태를 확인하지 못해 명령을 잠갔습니다.",
      );
    }
  }, [viewToken]);

  const issueStreamSession = useCallback(async () => {
    try {
      const session = await apiRequest<StreamSessionResponse>("/api/stream-session", {
        method: "POST",
        token: operatorToken,
        credentials: "include",
      });
      setStreamReady(true);
      setStreamGeneration((current) => current + 1);
      setNotice(`스트림 세션 쿠키가 발급되었습니다 (${session.max_age_seconds}초).`);
    } catch (caught) {
      setStreamReady(false);
      setError(
        caught instanceof ApiError ? caught.message : "스트림 세션을 발급하지 못했습니다.",
      );
    }
  }, [operatorToken]);

  useEffect(() => {
    void refreshState();
    void issueStreamSession();
  }, [refreshState, issueStreamSession]);

  function gate(kind: RobotCommandKind): boolean {
    return isCommandEnabled(runtime, motionRobot, kind, {
      sending,
      conflictLock,
      teachingUnacked,
      telemetryStale,
      wsState,
    });
  }

  async function send(kind: RobotCommandKind): Promise<void> {
    if (!gate(kind)) {
      return;
    }
    inFlight.current += 1;
    setSending(true);
    setError(null);
    setNotice(null);
    setToast(null);
    const payload =
      kind === "jog"
        ? {
            command_id: crypto.randomUUID(),
            kind,
            axis: form.axis,
            distance: form.distance,
            speed_ratio: form.speedRatio,
          }
        : { command_id: crypto.randomUUID(), kind };
    try {
      const result = await apiRequest<RobotCommandResponse>("/api/robot/commands", {
        method: "POST",
        token: operatorToken,
        body: payload,
      });
      setLastSent({ commandId: result.command_id, kind });
      await refreshState();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 409) {
        setConflictLock(true);
        setError("다른 동작이 진행 중입니다");
        return;
      }
      if (caught instanceof ApiError && caught.status === 422) {
        const reason =
          typeof caught.body.message === "string" && caught.body.message.length > 0
            ? caught.body.message
            : caught.message;
        setToast(reason);
        return;
      }
      setError(caught instanceof ApiError ? caught.message : "명령 전송에 실패했습니다.");
    } finally {
      inFlight.current -= 1;
      if (inFlight.current <= 0) {
        inFlight.current = 0;
        setSending(false);
      }
    }
  }

  function onJogSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void send("jog");
  }

  const homeEnabled = gate("home");
  const stopEnabled = gate("stop");
  const gripperOpenEnabled = gate("gripper_open");
  const estopEnabled = gate("emergency_stop");
  const jogEnabled = gate("jog") && form.distance !== 0 && Number.isFinite(form.distance);
  const enabledList = enabledCommands(runtime, motionRobot, {
    teachingUnacked,
    telemetryStale,
    wsState,
  });
  const gatedTaskPanel =
    isValidElement(taskPanel)
      ? cloneElement(taskPanel as ReactElement<{ teachingUnacked?: boolean }>, {
          teachingUnacked,
        })
      : taskPanel;

  return (
    <section className="panel" aria-labelledby="command-panel-heading">
      <div className="panel-header">
        <h2 id="command-panel-heading">파지 실습</h2>
        <div className="panel-actions">
          <button type="button" onClick={() => void refreshState()}>
            상태 갱신
          </button>
          <button type="button" onClick={() => void issueStreamSession()}>
            스트림 세션
          </button>
        </div>
      </div>
      <p className="muted">관측이 오기 전에는 홈·조그가 잠깁니다. 강제 정지는 잠기지 않습니다.</p>
      <ErrorBanner message={error} />
      <Toast message={toast} onDismiss={() => setToast(null)} />
      {notice !== null ? (
        <p className="banner banner-info" role="status">
          {notice}
        </p>
      ) : null}
      <TeachingAlarm
        active={teachingActive}
        acknowledged={teachingAcknowledged}
        onAcknowledge={() => setTeachingAck(true)}
      />
      <div className="practice-workspace">
        <div className="practice-camera">
          <h3>물체 선택</h3>
          <p className="muted">상자는 영상이 아니라 관측 소켓입니다. 눌러 고르십시오.</p>
        <CameraStream
          ready={streamReady}
          generation={streamGeneration}
          onRetry={() => void issueStreamSession()}
          detections={detections}
          wsState={wsState}
          selectedDetectionId={selectedDetectionId}
          emphasisDetectionId={emphasisDetectionId}
          onSelectDetection={onSelectDetection}
        />
        {graspPreview}
        </div>
        {gatedTaskPanel}
      </div>
      <details className="plane observed-plane" data-testid="observed-plane">
        <summary>로봇 관측 상세</summary>
        <p className="muted">마지막으로 조회한 로봇 상태입니다. 보낸 명령으로 채우지 않습니다.</p>
        <RobotSnapshotPanel snapshot={observed} source="GET /api/robot 폴링" />
        <dl className="facts">
          <div>
            <dt>상세</dt>
            <dd data-testid="robot-snapshot-detail">
              {observed === null ? "—" : observed.detail === "" ? "없음" : observed.detail}
            </dd>
          </div>
          <div>
            <dt>현재 활성</dt>
            <dd>{enabledList.length === 0 ? "없음" : enabledList.join(", ")}</dd>
          </div>
          <div>
            <dt>런타임</dt>
            <dd data-testid="robot-runtime-status">{runtime?.status ?? "—"}</dd>
          </div>
        </dl>
      </details>
      <div className="plane command-plane" data-testid="command-plane">
        <p className="plane-kicker">전송</p>
        <h3 className="plane-title">보낸 명령</h3>
        <p className="muted">여기 값은 전송 기록입니다. 로봇 좌표가 아닙니다.</p>
        {teachingUnacked ? (
          <p className="banner banner-warn" role="status" data-testid="teaching-command-lock">
            직접교시 알람을 확인하기 전에는 홈·조그·정지를 보내지 않습니다.
          </p>
        ) : null}
        {telemetryStale ? (
          <p className="banner banner-warn" role="status" data-testid="telemetry-delay-warning">
            {TELEMETRY_DELAY_WARNING}
          </p>
        ) : null}
        {lastSent !== null ? (
          <p className="last-sent" data-testid="last-sent-command" role="status">
            마지막 전송: {lastSent.kind} ({lastSent.commandId})
          </p>
        ) : (
          <p className="last-sent" data-testid="last-sent-command">
            아직 전송한 명령이 없습니다.
          </p>
        )}
        <div className="command-row">
          <button
            type="button"
            data-testid="command-home"
            disabled={!homeEnabled}
            onClick={() => void send("home")}
          >
            Home
          </button>
          <button
            type="button"
            data-testid="command-stop"
            disabled={!stopEnabled}
            onClick={() => void send("stop")}
          >
            Stop
          </button>
          <button
            type="button"
            data-testid="command-gripper-open"
            disabled={!gripperOpenEnabled}
            onClick={() => void send("gripper_open")}
          >
            그리퍼 열기
          </button>
          <button
            type="button"
            className="danger"
            data-testid="command-emergency-stop"
            disabled={!estopEnabled}
            onClick={() => void send("emergency_stop")}
          >
            강제 정지
          </button>
        </div>
        {/* 정지 3단(임재범 09-07): 웹 경로는 브라우저·네트워크·web-api·ROS·DDS·컨트롤러가 전부
            살아야 동작하고 안전 등급이 없다. 진짜 비상은 물리 버튼이고, 이 표기는 상시 보인다.
            버튼 라벨은 「강제 정지」(작전 T60, §8-3) — MoveStop(1)에도 ServoOff(3)에도 참인 이름.
            내부 kind `emergency_stop` 과 data-testid 는 그대로(API·테스트·ADR 파급 없음). */}
        <p className="muted" role="note" data-testid="physical-estop-notice">
          진짜 비상은 빨간 물리 버튼입니다. 이 화면의 버튼은 그것을 대신하지 않습니다.
        </p>
        {/* 「보냈다 ≠ 됐다」를 정작 가장 중요한 버튼에 안 걸어 뒀던 자리다.
            서보를 끄는지는 노드 파라미터 `estop_primitive` 가 정하는데(09-08 실기에서
            `move_stop` 이라 서보가 안 꺼지는 것이 확인됐다), 그 값도 ServoOff 판정
            결과(verdict)도 웹 계층에 오지 않는다. 그러니 화면은 값을 아는 척하지
            않는다 — 「현재 설정: move_stop」이라 적으면 파라미터가 바뀐 날 화면이
            거짓말을 한다. 아는 것(보냈다)과 모르는 것(꺼졌나)을 가르고 아는 사람에게
            넘긴다. */}
        <p className="banner banner-warn" role="note" data-testid="estop-scope-notice">
          <strong>「강제 정지」는 팔을 세웁니다. 서보가 꺼지는지는 이 화면이 확인하지 못합니다.</strong>{" "}
          설정에 따라 서보가 켜진 채로 멈출 수 있고, 꺼졌더라도 이 화면은 그것을 되읽지
          않습니다. 확실한 수단은 펜던트의 빨간 물리 버튼입니다.
        </p>
        <form className="jog-form" onSubmit={onJogSubmit}>
          <label>
            축
            <select
              value={form.axis}
              onChange={(event) =>
                setForm((current) => ({ ...current, axis: parseJogAxis(event.target.value) }))
              }
            >
              {JOG_AXES.map((axis) => (
                <option key={axis} value={axis}>
                  {axis}
                </option>
              ))}
            </select>
          </label>
          <label>
            거리
            <input
              type="number"
              step="0.1"
              min={-10}
              max={10}
              value={form.distance}
              onChange={(event) =>
                setForm((current) => ({ ...current, distance: Number(event.target.value) }))
              }
            />
          </label>
          <label>
            속도 비율
            <input
              type="number"
              step="0.05"
              min={0.05}
              max={0.5}
              value={form.speedRatio}
              onChange={(event) =>
                setForm((current) => ({ ...current, speedRatio: Number(event.target.value) }))
              }
            />
          </label>
          <button type="submit" data-testid="command-jog" disabled={!jogEnabled}>
            Jog
          </button>
        </form>
      </div>
      <dl className="facts">
        <div>
          <dt>허용 목록</dt>
          <dd>{snapshotsReady ? ROBOT_COMMAND_ALLOWLIST.join(", ") : "미수신"}</dd>
        </div>
        <div>
          <dt>스트림 쿠키</dt>
          <dd>{streamReady ? "발급됨" : "없음"}</dd>
        </div>
      </dl>
    </section>
  );
}

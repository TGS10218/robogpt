import { useEffect, useMemo, useRef, useState } from "react";

import { AppShell } from "../components/AppShell";
import { BringupPanel } from "../components/BringupPanel";
import { GraspTargetPreview, type GraspExecutionTarget } from "../components/GraspTargetPreview";
import { Scan3dMapControl } from "../components/Scan3dMapControl";
import { GripResultPanel } from "../components/GripResultPanel";
import { ObservationLive } from "../components/ObservationLive";
import { PickPlacePanel } from "../components/PickPlacePanel";
import { PracticeTestCommand } from "../components/PracticeTestCommand";
import { ReviewQueue } from "../components/ReviewQueue";
import { RuntimeStopPanel } from "../components/RuntimeStopPanel";
import { SceneObservation } from "../components/SceneObservation";
import { RobotCommandPanel } from "../components/RobotCommandPanel";
import { TelemetryStatus } from "../components/TelemetryStatus";
import { useOperatorSession } from "../hooks/useOperatorSession";
import { useBringupStatus } from "../hooks/useBringupStatus";
import { useApiHealth } from "../hooks/useApiHealth";
import {
  describePickPlaceReject,
  detectionStartRequest,
  httpPickAndPlace,
  type PickPlaceRejectView,
} from "../lib/pickPlace";
import type { MotionProfile } from "@shared/types";
import { captureDetection, NO_SELECTION, reconcileSelection } from "../lib/selection";
import { ROBOT_SNAPSHOT_THRESHOLDS } from "../lib/stalenessPolicy";
import {
  graspQueryStatus,
  describeGraspObservation,
  TELEMETRY_DELAY_WARNING,
  type TelemetryDetection,
} from "../lib/telemetry";

/**
 * 클릭 잡기 실습. 한 줄 테스트 명령은 대화를 쌓지 않는다.
 */
export default function PracticePage() {
  const session = useOperatorSession();
  const [selection, setSelection] = useState(NO_SELECTION);
  const [executionTarget, setExecutionTarget] = useState<GraspExecutionTarget | null>(null);
  const [motionProfile, setMotionProfile] = useState<MotionProfile>("safe");
  const [startError, setStartError] = useState<PickPlaceRejectView | null>(null);
  const [sending, setSending] = useState(false);
  const inFlight = useRef(false);
  const [accepted, setAccepted] = useState<{ taskId: string; observed: boolean } | null>(null);

  const detections = session.detections;
  const robot = session.robot;
  const runtime = session.runtime;
  const telemetry = session.telemetry;
  const tokens = session.tokens;
  const telemetryStale = session.telemetryStale;
  const health = useApiHealth();
  const bringup = useBringupStatus(tokens.viewToken);

  useEffect(() => {
    setSelection((current) => reconcileSelection(current, detections));
  }, [detections]);

  const awaitingTask = accepted !== null && !accepted.observed && runtime?.task_id !== accepted.taskId;
  const startBlockReason = sending
    ? "잡기 요청을 보내는 중입니다."
    : awaitingTask
      ? "요청이 접수됐습니다. 해당 작업의 관측을 기다립니다."
      : !telemetry.isConnected
        ? "실시간 관측 연결을 기다립니다."
        : telemetryStale
          ? TELEMETRY_DELAY_WARNING
          : null;

  async function startGrasp(detectionId: string): Promise<void> {
    if (inFlight.current || startBlockReason !== null) return;
    inFlight.current = true;
    setSending(true);
    setStartError(null);
    setAccepted(null);
    const label =
      selection.status === "live" || selection.status === "captured"
        ? selection.detection.label
        : selection.status === "lost"
          ? selection.label
          : "";
    setExecutionTarget({ detectionId, label });
    setSelection(NO_SELECTION);
    try {
      const accepted = await httpPickAndPlace.start(
        detectionStartRequest(detectionId, motionProfile), tokens.operatorToken,
      );
      setAccepted({ taskId: accepted.task_id, observed: false });
    } catch (error: unknown) {
      setStartError(describePickPlaceReject(error));
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }

  useEffect(() => {
    if (accepted !== null && !accepted.observed && runtime?.task_id === accepted.taskId) {
      setAccepted({ ...accepted, observed: true });
    }
  }, [accepted, runtime?.task_id]);
  const selectedDetectionId = useMemo(
    () => (selection.status === "none" ? null : selection.detectionId),
    [selection],
  );

  const grasp = telemetry.telemetry?.grasp;
  const graspStatus = graspQueryStatus(grasp);
  const plannedGraspWidthM =
    graspStatus === "ready" && grasp?.chosen != null ? grasp.chosen.width_m : null;
  const emphasisDetectionId =
    graspStatus === "ready" && grasp?.chosen != null
      ? grasp.chosen.detection_id
      : (executionTarget?.detectionId ?? null);

  if (!session.ready) {
    return <p className="page">세션을 읽는 중입니다.</p>;
  }

  return (
    <AppShell
      current="practice"
      operatorToken={tokens.operatorToken}
      viewToken={tokens.viewToken}
    >
      <div className="practice-halt" data-testid="practice-halt">
        <RuntimeStopPanel
          compact
          operatorToken={tokens.operatorToken}
          runtime={runtime}
          observedAt={robot?.observed_at}
          now={session.now}
          thresholds={ROBOT_SNAPSHOT_THRESHOLDS}
        />
      </div>

      <ObservationLive
        health={health}
        bringup={bringup.probe}
        wsState={telemetry.state}
        detections={detections}
        robot={robot}
        runtime={runtime}
        hasEnvelope={telemetry.telemetry != null}
      />

      <BringupPanel
        operatorToken={tokens.operatorToken}
        probe={bringup.probe}
        onObserved={bringup.refresh}
      />

      <header>
        <h1>물체 잡기 실습</h1>
        <p>상자를 고르고 「잡기 시작」을 누르십시오. 한 줄 테스트는 아래, 대화는 RoboGPT 입니다.</p>
        <Scan3dMapControl detections={detections} operatorToken={tokens.operatorToken} />
        <fieldset className="motion-profile" data-testid="motion-profile">
          <legend>모션 프로필</legend>
          <label>
            <input
              type="radio"
              name="motion-profile"
              value="safe"
              checked={motionProfile === "safe"}
              data-testid="motion-profile-safe"
              onChange={() => setMotionProfile("safe")}
            />
            안전 (단계별)
          </label>
          <label>
            <input
              type="radio"
              name="motion-profile"
              value="fly_in"
              checked={motionProfile === "fly_in"}
              data-testid="motion-profile-fly-in"
              onChange={() => setMotionProfile("fly_in")}
            />
            유려 (비행 중 미리 닫기)
          </label>
        </fieldset>
      </header>

      <RobotCommandPanel
        operatorToken={tokens.operatorToken}
        viewToken={tokens.viewToken}
        detections={detections}
        selectedDetectionId={selectedDetectionId}
        emphasisDetectionId={emphasisDetectionId}
        graspPreview={
          <GraspTargetPreview
            grasp={grasp}
            detections={detections}
            pending={executionTarget}
          />
        }
        onSelectDetection={(detection: TelemetryDetection) =>
          setSelection(captureDetection(detection))
        }
        liveRobot={robot}
        telemetryStale={telemetryStale}
        wsState={telemetry.state}
        taskPanel={<PickPlacePanel
          selection={selection}
          runtime={runtime}
          robot={robot}
          client={httpPickAndPlace}
          moveContractMissing={false}
          planOnServer
          startLabel="잡기 시작"
          startBlockReason={startBlockReason}
          progressTaskId={accepted?.taskId ?? null}
          startError={startError}
          grasp={grasp}
          onClearSelection={() => setSelection(NO_SELECTION)}
          onStart={(detectionId) => { void startGrasp(detectionId); }}
        />}
      />

      <PracticeTestCommand operatorToken={tokens.operatorToken} />

      <TelemetryStatus snapshot={telemetry} now={session.now} thresholds={ROBOT_SNAPSHOT_THRESHOLDS} />

      <SceneObservation />

      <div data-testid="page-grip-result">
        <span hidden data-testid="grasp-query-status" data-status={graspStatus}>
          {graspStatus}
        </span>
        <GripResultPanel
          result={null}
          plannedGraspWidthM={plannedGraspWidthM}
          emptyCopy={describeGraspObservation(grasp)}
        />
        {graspStatus === "ready" && grasp?.chosen != null ? (
          <dl className="facts" data-testid="grasp-evidence">
            <div>
              <dt>strategy</dt>
              <dd data-testid="grasp-strategy">{grasp.chosen.strategy}</dd>
            </div>
            <div>
              <dt>quality</dt>
              <dd data-testid="grasp-quality">{grasp.chosen.quality}</dd>
            </div>
            <div>
              <dt>시도</dt>
              <dd data-testid="grasp-attempt">
                시도 {grasp.attempt} / {grasp.attempt_budget}
              </dd>
            </div>
            {grasp.chosen.semantic_part !== "" ? (
              <div>
                <dt>부위</dt>
                <dd data-testid="grasp-semantic-part">{grasp.chosen.semantic_part}</dd>
              </div>
            ) : null}
            {grasp.force_n != null ? (
              <div>
                <dt>힘</dt>
                <dd data-testid="grasp-force">{grasp.force_n}</dd>
              </div>
            ) : null}
          </dl>
        ) : null}
      </div>

      <ReviewQueue operatorToken={tokens.operatorToken} viewToken={tokens.viewToken} />
    </AppShell>
  );
}

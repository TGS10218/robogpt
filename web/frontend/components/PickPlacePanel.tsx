import {
  byQuality,
  describeQuery,
  partWarning,
  widthVerdict,
  DEFAULT_GRIPPER_LIMITS,
  NOT_ASKED,
  type CandidateQuery,
  type GripperLimits,
} from "../lib/graspCandidates";
import {
  dedupe,
  MOVE_CONTRACT_MISSING,
  ROUTE_MISSING,
  type Blocker,
} from "../lib/pickPlaceBlockers";
import { unavailablePickAndPlace, type PickAndPlaceClient, type PickPlaceRejectView } from "../lib/pickPlace";
import { selectionSummary, type SelectionState } from "../lib/selection";
import type { GripResult } from "../lib/gripResult";
import type { GraspObservation, RobotSnapshot, RuntimeSnapshot } from "../types/control";
import { GripResultPanel } from "./GripResultPanel";
import { PickPlaceErrorLog } from "./PickPlaceErrorLog";
import { PickPlaceProgress } from "./PickPlaceProgress";

interface PickPlacePanelProps {
  selection: SelectionState;
  runtime: RuntimeSnapshot | null | undefined;
  robot: RobotSnapshot | null | undefined;
  client?: PickAndPlaceClient;
  onClearSelection?: () => void;
  /** 파지 후보 조회 상태. 기본은 「아직 안 물어봄」입니다. */
  candidates?: CandidateQuery;
  /** 측정값이라 주입받습니다. 주지 않으면 폭 판정을 보류합니다. */
  gripperLimits?: GripperLimits;
  /** 파지 판정이 성립하는 부위 목록. 서버가 정합니다. */
  graspableParts?: readonly string[] | null;
  /** 기존 prop 이름 유지. 실제 장비 실행 경로 연결이 확인돼야 false입니다. */
  moveContractMissing?: boolean;
  /** PLAN 은 서버가 합니다. true 이면 화면의 후보 미리보기를 시작 막이로 쓰지 않습니다. */
  planOnServer?: boolean;
  startLabel?: string;
  /** 요청 중 또는 관측 연결 부재 등 페이지가 아는 실행 차단 사유. */
  startBlockReason?: string | null;
  /** undefined=현재 런타임 표시, null=미접수, 문자열=그 요청의 관측만 표시. */
  progressTaskId?: string | null;
  /** 클릭이 넘기는 것은 선택한 원본 detection_id뿐이다. 서버가 유효성을 검증한다. */
  onStart?: (detectionId: string) => void;
  /**
   * 명령 패널이 관측과 확인 상태를 들고 여기로 넘깁니다 — 이 패널이
   * robot_state 를 다시 해석하지 않습니다.
   */
  teachingUnacked?: boolean;
  /** 마지막 그리퍼 응답. 없으면 빈 칸입니다 — 성공으로 채우지 않습니다. */
  gripResult?: GripResult | null;
  /** HTTP 시작 거절. 진행 칸이 task_id 로 가려도 원문을 옆에서 본다. */
  startError?: PickPlaceRejectView | null;
  /** WS grasp. 키 부재는 PLAN 전. */
  grasp?: GraspObservation | null;
}

/** ADR 0004 결정 3 의 상태 게이트: IDLE · CONNECTED · not MOVING. */
export function gateReason(
  runtime: RuntimeSnapshot | null | undefined,
  robot: RobotSnapshot | null | undefined,
): string | null {
  if (runtime == null || robot == null) {
    return "로봇·런타임 상태를 아직 읽지 못했습니다.";
  }
  if (robot.link !== "connected") {
    return "로봇이 연결돼 있지 않습니다.";
  }
  if (runtime.status !== "idle") {
    return "런타임이 대기 상태가 아닙니다.";
  }
  if (robot.motion === "moving") {
    return "로봇이 이동 중입니다.";
  }
  return null;
}

/**
 * Pick & Place.
 *
 * 화면이 지키는 것은 하나입니다 — **모르는 것과 없는 것을 같은 모습으로 보여
 * 주지 않는다.** 선택이 무효인 것, 후보를 안 물어본 것, 후보가 0개인 것,
 * 조회가 실패한 것은 전부 다릅니다.
 */
export function PickPlacePanel({
  selection,
  runtime,
  robot,
  client = unavailablePickAndPlace,
  onClearSelection,
  candidates = NOT_ASKED,
  gripperLimits = DEFAULT_GRIPPER_LIMITS,
  graspableParts = null,
  moveContractMissing = true,
  planOnServer = false,
  startLabel = "잡아서 놓기 시작",
  startBlockReason = null,
  progressTaskId,
  onStart,
  teachingUnacked = false,
  gripResult = null,
  startError = null,
  grasp = null,
}: PickPlacePanelProps) {
  const availability = client.availability();
  const gate = gateReason(runtime, robot);
  const hasLiveTarget = selection.status === "live" ||
    (planOnServer && selection.status === "captured");

  const blockers: Blocker[] = [];
  if (startBlockReason !== null) {
    blockers.push({ code: "start_unavailable", text: startBlockReason, owner: "운영자" });
  }
  if (!availability.available) {
    blockers.push({ ...ROUTE_MISSING, text: availability.reason });
  }
  if (moveContractMissing) {
    blockers.push(MOVE_CONTRACT_MISSING);
  }
  if (onStart === undefined) {
    blockers.push({
      code: "execution_unavailable",
      // 「준비 중」이 아니라 무엇이 없는지를 적습니다. 페이지가 실행 핸들러를
      // 주입하지 않은 상태이고, 그것이 확인 가능한 사실입니다.
      text: "웹 실행 핸들러 미연결 (페이지가 onStart 를 주입하지 않음).",
      owner: "개발",
    });
  }
  if (!hasLiveTarget) {
    blockers.push(
      selection.status === "lost"
        ? {
            code: "selection_lost",
            text: "선택한 대상을 화면에서 놓쳤습니다. 다시 고르십시오.",
            owner: "운영자",
          }
        : { code: "no_selection", text: "집을 대상을 화면에서 고르십시오.", owner: "운영자" },
    );
  }
  if (!planOnServer) {
    if (candidates.status === "notAsked") {
      blockers.push({
        code: "candidates_not_asked",
        text: "파지 후보를 아직 조회하지 않았습니다.",
        owner: "운영자",
      });
    }
    if (candidates.status === "empty") {
      blockers.push({
        code: "candidates_empty",
        text: "현재 관측에서 파지 후보를 찾지 못했습니다. 물체와 카메라 상태를 확인해 주세요.",
        owner: "운영자",
      });
    }
    if (candidates.status === "loading" || candidates.status === "failed") {
      blockers.push({ code: "candidates_unavailable", text: describeQuery(candidates), owner: "운영자" });
    }
    if (candidates.status === "ready" && (
      candidates.candidates.length === 0 ||
      candidates.candidates.some((candidate) => candidate.detection_id !== (hasLiveTarget ? selection.detectionId : null))
    )) {
      blockers.push({ code: "candidates_unavailable", text: "선택한 대상의 파지 후보를 다시 확인해야 합니다.", owner: "운영자" });
    }
  }
  if (teachingUnacked) {
    blockers.push({
      code: "teaching_unacked",
      text: "직접교시(콕핏)가 관측됐습니다. 알람을 확인하기 전에는 잡아서 놓기를 시작하지 않습니다.",
      owner: "운영자",
    });
  }
  if (gate !== null) {
    blockers.push({ code: "state_gate", text: gate, owner: "운영자" });
  }
  const list = dedupe(blockers);
  const enabled = list.length === 0;
  const ranked = candidates.status === "ready" ? byQuality(candidates.candidates) : [];

  return (
    <section className="panel pickplace-panel" aria-labelledby="pickplace-heading">
      <p className="plane-kicker">선택한 물체</p>
      <h2 id="pickplace-heading">{planOnServer ? "잡기 실습" : "잡아서 놓기"}</h2>
      <p className="muted">카메라에서 물체를 선택하고 실행 준비 상태를 확인하세요.</p>

      <p
        className="pickplace-selection"
        data-testid="pickplace-selection"
        data-status={selection.status}
        role="status"
        aria-live="polite"
      >
        {selectionSummary(selection)}
      </p>

      {selection.status === "captured" ? (
        <div className="banner banner-info" data-testid="pickplace-captured">
          <p>클릭 당시 관측을 선택했습니다. 시작할 때 서버가 유효성을 확인합니다.
            물체를 옮겼다면 현재 상자를 다시 선택하세요.</p>
          {onClearSelection !== undefined ? (
            <button type="button" data-testid="pickplace-clear" onClick={onClearSelection}>
              선택 지우기
            </button>
          ) : null}
        </div>
      ) : null}

      {selection.status !== "none" ? (
        <details className="pickplace-target-id"><summary>선택 정보</summary>
        <p className="muted" data-testid="pickplace-detection-id">
          detection_id: <code>{selection.detectionId}</code>
        </p>
        </details>
      ) : null}

      {selection.status === "lost" ? (
        <div className="banner banner-warn" role="alert" data-testid="pickplace-lost">
          <p>
            골라 둔 대상이 현재 프레임에 없습니다. 같은 물체로 보여도 화면이 임의로 다시
            이어붙이지 않습니다 — 다른 물체를 집을 수 있기 때문입니다. 다시 누르면 그 프레임의
            대상으로 새로 고릅니다.
          </p>
          {onClearSelection !== undefined ? (
            <button type="button" data-testid="pickplace-clear" onClick={onClearSelection}>
              선택 지우기
            </button>
          ) : null}
        </div>
      ) : null}

      {/* 「안 물어봄」·「0개」·「실패」가 각각 다른 문구로 나옵니다. */}
      <p
        className="pickplace-candidates-status"
        data-testid="pickplace-candidates-status"
        data-status={candidates.status}
        role="status"
        aria-live="polite"
      >
        {planOnServer && candidates.status === "notAsked"
          ? "잡기 시작 후 서버가 선택한 관측의 파지 후보를 확인합니다."
          : describeQuery(candidates)}
      </p>

      {ranked.length > 0 ? (
        <ol className="pickplace-candidates" data-testid="pickplace-candidates">
          {ranked.map((item, index) => {
            const verdict = widthVerdict(item.width_m, gripperLimits);
            const warning = partWarning(item.semantic_part, graspableParts);
            return (
              <li
                key={`${item.detection_id}:${index}`}
                data-testid="pickplace-candidate"
                data-width-verdict={verdict.kind}
              >
                <span className="pickplace-candidate-head">
                  품질 {item.quality.toFixed(3)} · {item.semantic_part} · {item.strategy}
                </span>
                {verdict.kind !== "ok" ? (
                  <span className="pickplace-candidate-note" data-testid="pickplace-width-note">
                    {verdict.text}
                  </span>
                ) : null}
                {warning !== null ? (
                  <span className="pickplace-candidate-note" data-testid="pickplace-part-note">
                    {warning}
                  </span>
                ) : null}
              </li>
            );
          })}
        </ol>
      ) : null}

      <button
        type="button"
        className="pickplace-start"
        data-testid="pickplace-start"
        disabled={!enabled}
        aria-describedby="pickplace-blockers"
        onClick={() => {
          if (!enabled || selection.status === "none" || selection.status === "lost") return;
          onStart?.(selection.detectionId);
        }}
      >
        {startLabel}
      </button>

      <ul className="pickplace-blockers" id="pickplace-blockers" data-testid="pickplace-blockers">
        {list.map((blocker) => (
          <li key={blocker.code} data-testid="pickplace-blocker" data-code={blocker.code}>
            {/* 누구를 기다리는 중인지가 화면에 있어야 합니다. 데이터에는 남아
                있었는데 렌더에서 빠져 있었습니다. */}
            <span className="pickplace-blocker-owner" data-testid="pickplace-blocker-owner">
              {blocker.owner}
            </span>{" "}
            {blocker.text}
          </li>
        ))}
      </ul>
      <PickPlaceErrorLog startError={startError} runtime={runtime} grasp={grasp} />
      <PickPlaceProgress runtime={
        progressTaskId === undefined || (progressTaskId !== null && runtime?.task_id === progressTaskId)
          ? runtime : null
      } />
      <GripResultPanel result={gripResult} />
    </section>
  );
}

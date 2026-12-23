import type { RobotSnapshot } from "../types/control";
import type { StalenessThresholds } from "../lib/staleness";
import { fieldPresence, NOT_DEPLOYED_TEXT } from "../lib/fieldPresence";
import { formatAxes, rawAxes } from "../lib/formatAxes";
import { LINK_STALE_TEXT } from "../lib/stalenessPolicy";
import { observationAge } from "../lib/staleness";
import { ObservationAge } from "./ObservationAge";

type SixAxis = RobotSnapshot["tcp_mm_deg"];

interface RobotSnapshotPanelProps {
  snapshot: RobotSnapshot | null | undefined;
  /** 나이 계산 기준. 테스트가 시간을 고정할 수 있게 주입받습니다. */
  now?: number;
  thresholds?: StalenessThresholds | null;
  /**
   * 이 값들이 어디서 왔는지. 같은 패널이 화면에 두 번 그려지는데(WS 푸시와 REST
   * 폴링) 출처가 안 적혀 있으면 둘이 어긋났을 때 어느 쪽이 참인지 알 수 없습니다.
   */
  source?: string;
}

/**
 * 이 패널에는 규칙이 **둘** 있고 서로 반대처럼 보이지만 대상이 다릅니다.
 *
 * **관측값 칸은 비워 둡니다.** TCP·관절·관측 시각이 없으면 「없음」·「—」로
 * 메우지 않습니다. 없는 관측을 글자로 채우면 화면에 무언가 있는 것처럼 보입니다.
 *
 * **컨트롤러 상태 칸은 절대 비우지 않습니다.** 못 읽었으면 「확인 불가」라고
 * 적습니다(#390, ADR 0003 결정 3). 여기서 빈 칸은 「정상」으로 읽히기 때문입니다 —
 * 큐 31 의 「웹만 보는 사람은 E-Stop 걸린 것을 모른다」가 이 행이 생긴 이유입니다.
 *
 * 두 규칙이 부딪히는 것이 아니라, **모르는 것이 위험한 칸과 그렇지 않은 칸**이
 * 갈리는 것입니다.
 */
const LINK_TEXT: Record<string, string> = {
  connected: "연결됨",
  disconnected: "연결 끊김",
  stale: "관측 지연",
  error: "오류",
};

const MOTION_TEXT: Record<string, string> = {
  unknown: "불명",
  idle: "정지 상태",
  moving: "이동 중",
  stopped: "멈춤",
};

/**
 * 관측이 없으면 빈 칸입니다(기존 계약). 있으면 읽을 수 있게 다듬고, 원문은
 * `title` 로 남깁니다 — 반올림으로 잃은 것을 화면이 여전히 답할 수 있게.
 */
function SixAxisCell({ values, testId }: { values: SixAxis | undefined; testId: string }) {
  if (values == null) {
    return <dd data-testid={testId} />;
  }
  return (
    <dd data-testid={testId} title={rawAxes(values)}>
      {formatAxes(values)}
    </dd>
  );
}

function formatObservedAt(value: string | null | undefined): string {
  return value ?? "";
}

/** 모르는 값이 오면 감추지 않고 원문 그대로 보여 줍니다. */
function label(table: Record<string, string>, value: string | undefined): string {
  if (value === undefined) {
    return "";
  }
  return table[value] ?? value;
}

// GetRobotState.srv numbering. Kept here, not in the message: the wire carries
// the number and the name is a display concern.
const ROBOT_STATE_NAMES: Record<number, string> = {
  0: "INITIALIZING",
  1: "STANDBY",
  2: "MOVING",
  3: "SAFE_OFF",
  4: "TEACHING",
  5: "SAFE_STOP",
  6: "EMERGENCY_STOP",
  7: "HOMMING",
  8: "RECOVERY",
  9: "SAFE_STOP2",
  10: "SAFE_OFF2",
  11: "RESERVED",
  12: "RESERVED",
  13: "RESERVED",
  14: "RESERVED",
  15: "NOT_READY",
};

/** Never blank and never reassuring: an unread state says so (ADR 0003 decision 3). */
function formatRobotState(value: number | null | undefined): string {
  if (value == null) {
    return "확인 불가";
  }
  const name = ROBOT_STATE_NAMES[value];
  return name === undefined ? `확인 불가 (${value})` : `${value} ${name}`;
}

export function RobotSnapshotPanel({
  snapshot,
  now,
  thresholds,
  source,
}: RobotSnapshotPanelProps) {
  const observedAt = snapshot?.observed_at;
  const hasStamp = observedAt != null && observedAt !== "";
  const at = now ?? Date.now();
  /**
   * 임계를 넘으면 링크 칸의 「연결됨」을 지웁니다. 강조만으로는 부족합니다 —
   * 09-08 에 14.4시간과 8분짜리가 둘 다 `connected` 인 채로 서 있었습니다.
   * 임계를 주지 않으면(판정 불가) 원래 값을 그대로 둡니다. 모르면서 지우지 않습니다.
   */
  const stale = observationAge(observedAt, at, thresholds).level === "stale";
  // 「안 왔다」와 「null 이다」를 가릅니다. 전자는 배포 문제, 후자는 로봇 문제입니다.
  const statePresence = fieldPresence(snapshot, "robot_state");
  return (
    <dl className="facts" data-testid="robot-snapshot-panel">
      {source !== undefined ? (
        <div className="snapshot-source">
          <dt>출처</dt>
          <dd data-testid="robot-snapshot-source">{source}</dd>
        </div>
      ) : null}
      <div>
        <dt>링크</dt>
        <dd data-testid="robot-snapshot-link" data-stale={stale ? "true" : "false"}>
          {stale ? LINK_STALE_TEXT : label(LINK_TEXT, snapshot?.link)}
        </dd>
      </div>
      <div>
        <dt>모션</dt>
        <dd data-testid="robot-snapshot-motion">{label(MOTION_TEXT, snapshot?.motion)}</dd>
      </div>
      <div>
        <dt>컨트롤러 상태</dt>
        <dd data-testid="robot-snapshot-robot-state" data-presence={statePresence}>
          {statePresence === "notDeployed"
            ? NOT_DEPLOYED_TEXT
            : formatRobotState(snapshot?.robot_state)}
        </dd>
      </div>
      <div>
        <dt>TCP (mm/deg)</dt>
        <SixAxisCell values={snapshot?.tcp_mm_deg} testId="observed-tcp" />
      </div>
      <div>
        <dt>관절 (deg)</dt>
        <SixAxisCell values={snapshot?.joints_deg} testId="robot-snapshot-joints" />
      </div>
      <div>
        <dt>관측 시각</dt>
        <dd data-testid="robot-snapshot-observed-at">{formatObservedAt(observedAt)}</dd>
      </div>
      {hasStamp ? (
        <div>
          <dt>관측 경과</dt>
          <dd>
            <ObservationAge
              observedAt={observedAt}
              now={at}
              thresholds={thresholds}
              testId="robot-snapshot-age"
            />
          </dd>
        </div>
      ) : null}
    </dl>
  );
}

import type { RuntimeSnapshot } from "../types/control";

/**
 * 잡기 1단계 칸. transfer/release 는 「지금 하는 일」로 쓰지 않는다.
 * PickPlaceProgress 와 같은 키·인덱스다. 그 파일을 이 티켓에서 정리하지 않는다.
 */
const STAGE_1 = [
  ["plan", "경로 준비"],
  ["approach", "접근"],
  ["descend", "내려가기"],
  ["grip", "잡기"],
  ["lift", "들어 올리기"],
  ["done", "완료"],
] as const;

const STEP_BY_INDEX = [
  "plan",
  "approach",
  "descend",
  "grip",
  "lift",
  "transfer",
  "release",
  "retract",
  "home",
  "done",
] as const;

export type SituationKind = "reject" | "admission" | "progress" | "clarify" | "review";

export type SituationWeight = "low" | "high";

export interface SituationTurn {
  id: string;
  kind: SituationKind;
  text: string;
  weight: SituationWeight;
}

export interface SituationDetection {
  detection_id: string;
  label: string;
}

/**
 * 접수된 task_id 의 관측만 진행 문장에 쓴다. 다른 작업의 done 을 이 요청의
 * 완료로 읽지 않는다.
 */
export function visibleRuntime(
  runtime: RuntimeSnapshot | null | undefined,
  progressTaskId: string | null,
): RuntimeSnapshot | null {
  if (progressTaskId !== null && runtime?.task_id === progressTaskId) {
    return runtime;
  }
  return null;
}

function stage1Label(key: string): string | null {
  const found = STAGE_1.find(([item]) => item === key);
  return found === undefined ? null : found[1];
}

function isPickPlace(runtime: RuntimeSnapshot): boolean {
  return runtime.task_id?.startsWith("pick_and_place:") === true;
}

function stage1Key(runtime: RuntimeSnapshot): string | null {
  const fromMessage = stage1Label(runtime.message) !== null ? runtime.message : null;
  if (fromMessage !== null) {
    return fromMessage;
  }
  if (!Number.isInteger(runtime.step) || runtime.step === null) {
    return null;
  }
  const fromStep = STEP_BY_INDEX[runtime.step];
  if (fromStep === undefined || stage1Label(fromStep) === null) {
    return null;
  }
  return fromStep;
}

function observationTurn(runtime: RuntimeSnapshot): SituationTurn | null {
  if (!isPickPlace(runtime)) {
    return null;
  }
  if (runtime.status === "failed") {
    return {
      id: `failed:${runtime.revision}`,
      kind: "reject",
      text: `작업 실패 보고 — ${runtime.message}`,
      weight: "high",
    };
  }
  if (runtime.status === "stopping") {
    return {
      id: `stopping:${runtime.revision}`,
      kind: "reject",
      text: "중지 처리 중",
      weight: "high",
    };
  }
  if (runtime.message.startsWith("needs_review:")) {
    return {
      id: `review:${runtime.revision}`,
      kind: "review",
      text: "운영자 확인 대기 — 아래 승인 큐를 보십시오.",
      weight: "high",
    };
  }

  const key = stage1Key(runtime);
  if (key !== null) {
    const label = stage1Label(key);
    if (label === null) {
      return null;
    }
    return {
      id: `progress:${runtime.revision}:${key}`,
      kind: "progress",
      text: `${label} 보고`,
      weight: key === "lift" || key === "done" ? "high" : "low",
    };
  }

  const stepKey =
    Number.isInteger(runtime.step) && runtime.step !== null ? STEP_BY_INDEX[runtime.step] : undefined;
  if (stepKey === "transfer" || stepKey === "release" || stepKey === "retract" || stepKey === "home") {
    return {
      id: `later:${runtime.revision}`,
      kind: "progress",
      text: "1단계(집기) 이후의 보고입니다",
      weight: "low",
    };
  }
  return null;
}

function clarifyTurns(detections: readonly SituationDetection[] | undefined): SituationTurn[] {
  if (detections === undefined || detections.length < 2) {
    return [];
  }
  const counts = new Map<string, number>();
  for (const item of detections) {
    counts.set(item.label, (counts.get(item.label) ?? 0) + 1);
  }
  const turns: SituationTurn[] = [];
  for (const [label, count] of counts) {
    if (count < 2) {
      continue;
    }
    turns.push({
      id: `clarify:${label}`,
      kind: "clarify",
      text: `${label} ${count}개입니다. 상자를 클릭해 주세요.`,
      weight: "high",
    });
  }
  return turns;
}

/**
 * 지금 스냅샷에서 보이는 턴. revision 이 같으면 같은 목록이다 — 렌더마다
 * 문장을 쌓지 않는다. 문장의 출처는 관측·거절 code·검출 label 뿐이다.
 */
export function situationTurns(input: {
  runtime: RuntimeSnapshot | null | undefined;
  reject: { code?: string; text: string } | null;
  awaitingAdmission: boolean;
  detections: readonly SituationDetection[] | undefined;
}): SituationTurn[] {
  const turns: SituationTurn[] = [];
  if (input.reject !== null) {
    turns.push({
      id: `reject:${input.reject.code ?? ""}:${input.reject.text}`,
      kind: "reject",
      text: input.reject.text,
      weight: "high",
    });
  }
  if (input.awaitingAdmission) {
    turns.push({
      id: "admission",
      kind: "admission",
      text: "요청이 접수됐습니다. 해당 작업의 관측을 기다립니다.",
      weight: "low",
    });
  }
  if (input.runtime != null) {
    const observed = observationTurn(input.runtime);
    if (observed !== null) {
      turns.push(observed);
    }
  }
  turns.push(...clarifyTurns(input.detections));
  return turns;
}

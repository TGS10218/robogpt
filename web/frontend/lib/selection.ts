/**
 * 검출 선택 — 그리고 그 선택이 언제 무효가 되는지.
 *
 * ## 왜 무효화가 이 모듈의 본체인가
 *
 * `detection_id` 는 지금 객체 식별자가 아닙니다. `mapper.py:117` 이
 * `f"{sec}.{nanosec}:{index}"` 로 만듭니다 — **프레임 내 행 주소**입니다.
 * 검출은 ~29Hz 이므로 어떤 id 든 약 34ms 뒤 스트림에서 사라집니다.
 * ROS 발행과 별개로 웹 관측이 갱신될 때도 새 프레임 ID가 들어옵니다.
 *
 * **그래도 무효화는 남습니다.** 물체가 시야를 벗어났다 돌아오면 새 id 이고,
 * 트래커에 따라 옛 id 가 다른 물체에 붙기도 합니다. 「같은 id = 같은 물체」를
 * 무한정 믿을 수 없습니다.
 *
 * ## 프런트에서 메우지 않습니다
 *
 * IoU·중심점으로 프레임 간 연결을 하면 트래커를 UI 레이어에 잘못 재구현하는
 * 것이고, 화면마다 답이 달라져 관측 진실이 갈립니다. 그래서 이 모듈은 연결을
 * 시도하지 않습니다. `live` 선택은 소실을 보고하고, 서버 캐시를 사용하는
 * 클릭 경로는 `captured`로 원본 관측을 보관합니다. captured는 현재 물체가
 * 그 자리에 있다는 뜻이 아니며, 서버 TTL·후보 검증을 대신하지 않습니다.
 */

import type { TelemetryDetection, TelemetryDetections } from "./telemetry";

export type SelectionState =
  /** 아무것도 고르지 않았습니다. */
  | { status: "none" }
  /** 고른 대상이 현재 프레임에 있습니다. */
  | { status: "live"; detectionId: string; detection: TelemetryDetection }
  /** 클릭 당시 프레임을 보관. 현재 물체 추적이나 유효성 승인이 아니다. */
  | { status: "captured"; detectionId: string; detection: TelemetryDetection }
  /** 골랐는데 현재 프레임에 없습니다. 대상을 잃었습니다. */
  | { status: "lost"; detectionId: string; label: string };

export function selectDetection(detection: TelemetryDetection): SelectionState {
  return { status: "live", detectionId: detection.detection_id, detection };
}

/** 서버의 프레임 캐시에 보낼 원본 ID. TTL·후보 유효성은 서버가 검증한다. */
export function captureDetection(detection: TelemetryDetection): SelectionState {
  return { status: "captured", detectionId: detection.detection_id, detection };
}

export const NO_SELECTION: SelectionState = { status: "none" };

/**
 * 새 프레임이 왔을 때 선택 상태를 다시 계산합니다.
 *
 * 관측이 아직 없을 때(`observed == null`)는 「없어졌다」가 아니라 **모르는
 * 것**이므로 이전 상태를 그대로 둡니다. 미관측을 소실로 바꾸면 연결이 잠깐
 * 끊길 때마다 선택이 날아갑니다.
 */
export function reconcileSelection(
  current: SelectionState,
  observed: TelemetryDetections | null | undefined,
): SelectionState {
  if (current.status === "none" || current.status === "captured" || observed == null) {
    return current;
  }
  const found = observed.detections.find(
    (item) => item.detection_id === current.detectionId,
  );
  if (found !== undefined) {
    return { status: "live", detectionId: found.detection_id, detection: found };
  }
  const label = current.status === "live" ? current.detection.label : current.label;
  return { status: "lost", detectionId: current.detectionId, label };
}

export function selectionSummary(state: SelectionState): string {
  switch (state.status) {
    case "none":
      return "선택 없음 — 검출 상자를 누르십시오. 상자는 영상 픽셀이 아닙니다.";
    case "live":
      return `선택됨 · ${state.detection.label}`;
    case "captured":
      return `선택 당시 관측 · ${state.detection.label}`;
    case "lost":
      return `선택한 ${state.label} 을(를) 화면에서 놓쳤습니다.`;
  }
}

import type { GraspObservation } from "../types/control";
import { graspQueryStatus } from "../lib/telemetry";
import type { TelemetryDetections } from "../lib/telemetry";

export interface GraspExecutionTarget {
  detectionId: string;
  label: string;
}

interface GraspTargetPreviewProps {
  grasp?: GraspObservation | null;
  detections?: TelemetryDetections | null;
  /** 잡기 시작 때 고정한 클릭 대상. chosen 이 오기 전·empty 일 때 쓴다. */
  pending?: GraspExecutionTarget | null;
}

export type LiveIdMatch = "none" | "unknown" | "present" | "absent";

/** 클릭 id 는 프레임 주소다. 지금 상자에 있는지는 관측으로만 말한다. */
export function liveIdMatch(
  detectionId: string | null | undefined,
  detections: TelemetryDetections | null | undefined,
): LiveIdMatch {
  if (detectionId == null || detectionId === "") {
    return "none";
  }
  if (detections == null) {
    return "unknown";
  }
  return detections.detections.some((item) => item.detection_id === detectionId)
    ? "present"
    : "absent";
}

function formatWidthMm(widthM: number): string {
  return `${(widthM * 1000).toFixed(1)} mm`;
}

const LIVE_COPY: Record<Exclude<LiveIdMatch, "none">, string> = {
  unknown: "검출 미관측 — 지금 상자가 있는지는 모릅니다.",
  present:
    "현재 프레임에 같은 번호가 있어 위 영상을 강조합니다. 클릭 당시 사진이 아닙니다.",
  absent: "이 번호는 클릭 당시 프레임 주소라 지금 영상에는 없습니다.",
};

const PNG_SLOT_COPY =
  "점유 칸과 조(개구) 그림은 서버가 클릭 당시 프레임 PNG를 실어 주기 전에는 없습니다. 폭 숫자로 그리지 않습니다.";

/**
 * 실습 카메라 아래. 라이브 MJPEG 를 바꾸지 않고, 실행 대상 사실만 둔다.
 * GraspChosen 에 pose 가 없으므로 손가락을 투영하지 않는다.
 */
export function GraspTargetPreview({
  grasp = null,
  detections = null,
  pending = null,
}: GraspTargetPreviewProps) {
  const status = graspQueryStatus(grasp);
  const chosen = status === "ready" ? (grasp?.chosen ?? null) : null;
  const detectionId = chosen?.detection_id ?? pending?.detectionId ?? null;
  const label = chosen?.label ?? pending?.label ?? "";
  const match = liveIdMatch(detectionId, detections);
  const hasTarget = detectionId != null && detectionId !== "";

  return (
    <section
      className="grasp-target-preview"
      aria-labelledby="grasp-target-heading"
      data-testid="grasp-target-preview"
      data-has-target={hasTarget ? "true" : "false"}
    >
      <h3 id="grasp-target-heading">실행 대상</h3>
      {!hasTarget ? (
        <p className="muted" data-testid="grasp-target-empty">
          잡기를 시작하면 선택한 검출이 위 영상에서 강조됩니다.
        </p>
      ) : (
        <dl className="facts" data-testid="grasp-target-facts">
          <div>
            <dt>label</dt>
            <dd data-testid="grasp-target-label">{label === "" ? "—" : label}</dd>
          </div>
          <div>
            <dt>detection_id</dt>
            <dd data-testid="grasp-target-id">{detectionId}</dd>
          </div>
          {chosen != null ? (
            <>
              <div>
                <dt>strategy</dt>
                <dd data-testid="grasp-target-strategy">{chosen.strategy}</dd>
              </div>
              <div>
                <dt>계산한 개구폭</dt>
                <dd data-testid="grasp-target-width">{formatWidthMm(chosen.width_m)}</dd>
              </div>
              <div>
                <dt>quality</dt>
                <dd data-testid="grasp-target-quality">{chosen.quality}</dd>
              </div>
              {chosen.semantic_part !== "" ? (
                <div>
                  <dt>부위</dt>
                  <dd data-testid="grasp-target-part">{chosen.semantic_part}</dd>
                </div>
              ) : null}
            </>
          ) : (
            <div>
              <dt>chosen</dt>
              <dd data-testid="grasp-target-waiting">파지 계획이 아직 없습니다.</dd>
            </div>
          )}
        </dl>
      )}
      {match !== "none" ? (
        <p className="muted" data-testid="grasp-target-live" data-match={match}>
          {LIVE_COPY[match]}
        </p>
      ) : null}
      <div
        className="grasp-target-slot"
        data-testid="grasp-target-slot"
        data-has-image="false"
      >
        <p className="muted">{PNG_SLOT_COPY}</p>
      </div>
    </section>
  );
}

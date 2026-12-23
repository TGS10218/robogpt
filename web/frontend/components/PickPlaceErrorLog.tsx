import type { GraspObservation, RuntimeSnapshot } from "../types/control";
import type { PickPlaceRejectView } from "../lib/pickPlace";
import { describeGraspErrorCode } from "../lib/telemetry";

/** RuntimeSnapshot.step 표와 같은 키. 이 값이면 오류가 아니라 단계 보고. */
const STEP_KEYS = new Set([
  "plan",
  "pre_close",
  "approach",
  "descend",
  "grip",
  "lift",
  "transfer",
  "release",
  "retract",
  "done",
  "failed",
  "needs_review",
]);

interface PickPlaceErrorLogProps {
  startError?: PickPlaceRejectView | null;
  runtime?: RuntimeSnapshot | null;
  grasp?: GraspObservation | null;
}

export function pickPlaceErrorHasSignal({
  startError,
  runtime,
  grasp,
}: PickPlaceErrorLogProps): boolean {
  if (startError != null) {
    return true;
  }
  if (grasp != null && (grasp.last_error_code !== "" || grasp.last_error_message !== "")) {
    return true;
  }
  if (runtime == null) {
    return false;
  }
  if (runtime.status === "failed" || runtime.status === "stopping") {
    return true;
  }
  return runtime.message !== "" && !STEP_KEYS.has(runtime.message) && runtime.message !== "ready";
}

function wire(value: string | number | null | undefined): string {
  if (value === undefined) {
    return "(없음)";
  }
  if (value === null) {
    return "null";
  }
  if (value === "") {
    return '""';
  }
  return String(value);
}

/**
 * 잡기 옆 칸. HTTP 거절·런타임 message·grasp last_error 를 계약 필드명 그대로 둔다.
 * PLAN 실패는 status=failed 가 아니라 idle + 이 필드들이라, 단계 칸만 보면 이유가 사라진다.
 */
export function PickPlaceErrorLog({
  startError = null,
  runtime,
  grasp,
}: PickPlaceErrorLogProps) {
  const hasSignal = pickPlaceErrorHasSignal({ startError, runtime, grasp });
  const graspCode = grasp?.last_error_code ?? "";

  return (
    <section
      className="pickplace-error-log"
      data-testid="pickplace-error-log"
      data-has-signal={hasSignal ? "true" : "false"}
      aria-labelledby="pickplace-error-log-heading"
    >
      <h3 id="pickplace-error-log-heading">오류 · 서버 원문</h3>
      <p className="muted">
        경로 준비에서 멈추면 이유가 여기 있습니다. 화면이 문장을 바꾸거나 추정하지 않습니다.
      </p>

      {startError != null ? (
        <p
          className="banner banner-warn"
          role="alert"
          data-testid="pickplace-start-error"
          data-code={startError.code ?? ""}
        >
          {startError.text}
        </p>
      ) : null}

      {runtime?.status === "failed" ? (
        <p className="banner banner-error" role="alert" data-testid="pickplace-runtime-failed">
          {runtime.message}
        </p>
      ) : null}

      {grasp != null && graspCode !== "" ? (
        <p
          className="banner banner-warn"
          role="alert"
          data-testid="grasp-last-error"
          data-code={graspCode}
        >
          {describeGraspErrorCode(graspCode, grasp.last_error_message)}
        </p>
      ) : null}

      <dl className="facts pickplace-error-facts">
        <div>
          <dt>HTTP code</dt>
          <dd data-testid="pickplace-error-http-code">{wire(startError?.code)}</dd>
        </div>
        <div>
          <dt>HTTP message</dt>
          <dd data-testid="pickplace-error-http-message">{wire(startError?.serverMessage)}</dd>
        </div>
        <div>
          <dt>runtime.status</dt>
          <dd data-testid="pickplace-error-runtime-status">{wire(runtime?.status)}</dd>
        </div>
        <div>
          <dt>runtime.step</dt>
          <dd data-testid="pickplace-error-runtime-step">{wire(runtime?.step)}</dd>
        </div>
        <div>
          <dt>runtime.task_id</dt>
          <dd data-testid="pickplace-error-runtime-task">
            <code>{wire(runtime?.task_id)}</code>
          </dd>
        </div>
        <div>
          <dt>runtime.message</dt>
          <dd data-testid="pickplace-error-runtime-message">{wire(runtime?.message)}</dd>
        </div>
        <div>
          <dt>grasp.status</dt>
          <dd data-testid="pickplace-error-grasp-status">{wire(grasp?.status)}</dd>
        </div>
        <div>
          <dt>grasp.last_error_code</dt>
          <dd data-testid="pickplace-error-grasp-code">{wire(grasp?.last_error_code)}</dd>
        </div>
        <div>
          <dt>grasp.last_error_message</dt>
          <dd data-testid="pickplace-error-grasp-message">{wire(grasp?.last_error_message)}</dd>
        </div>
      </dl>
    </section>
  );
}

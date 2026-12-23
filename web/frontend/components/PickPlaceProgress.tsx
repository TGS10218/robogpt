import type { RuntimeSnapshot } from "../types/control";

/**
 * RuntimeSnapshot.step 인덱스 표. 칸을 그릴 때는 STAGE_1_KEYS 만 쓴다.
 * transfer/release 를 「지금 하는 일」로 제시하지 않는다.
 */
const STEPS = [
  ["plan", "경로 준비"],
  ["approach", "접근"],
  ["descend", "내려가기"],
  ["grip", "잡기"],
  ["lift", "들어 올리기"],
  ["transfer", "놓을 곳으로 이동"],
  ["release", "놓기"],
  ["retract", "물러나기"],
  ["home", "홈 복귀"],
  ["done", "완료"],
] as const;

const STAGE_1_KEYS = ["plan", "approach", "descend", "grip", "lift", "done"] as const;

type StepKey = (typeof STEPS)[number][0];

function isStage1Key(key: StepKey): boolean {
  return (STAGE_1_KEYS as readonly string[]).includes(key);
}

export function PickPlaceProgress({ runtime }: { runtime: RuntimeSnapshot | null | undefined }) {
  const isPickPlace = runtime?.task_id?.startsWith("pick_and_place:") === true;
  const index = isPickPlace && Number.isInteger(runtime?.step) ? runtime!.step! : -1;
  const step = STEPS[index];
  const failed = isPickPlace && runtime?.status === "failed";
  const stopping = isPickPlace && runtime?.status === "stopping";
  const needsReview = isPickPlace && runtime?.message.startsWith("needs_review:");
  // An idle snapshot can retain an old step. Only matching reports identify a stage;
  // lower stage numbers are not proof of completion (a retry can move backwards).
  const matches = step !== undefined && runtime?.message === step[0];
  const stage1 = step !== undefined && isStage1Key(step[0]);
  const active = !failed && !stopping && !needsReview && matches && stage1 &&
    (runtime?.status === "running" || (runtime?.status === "idle" && step[0] === "done"));
  const summary = failed ? "작업 실패 보고" : stopping ? "중지 처리 중" : needsReview ? "운영자 확인 대기"
    : active ? `${step[1]} 보고`
    : matches && !stage1 ? "1단계(집기) 이후의 보고입니다"
    : isPickPlace ? "진행 단계를 확인할 수 없습니다" : "파지 작업 보고 대기";

  return (
    <div className="pickplace-progress" data-testid="pickplace-progress">
      <h3>잡기 · 마지막 수신 상태</h3>
      <p role="status" data-testid="pickplace-progress-summary">{summary}</p>
      <ol aria-label="잡기 1단계 순서" className="pickplace-steps">
        {STEPS.filter(([key]) => isStage1Key(key)).map(([key, label], i) => (
          <li key={key} data-step={key}
            aria-current={active && step?.[0] === key ? "step" : undefined}
            data-active={active && step?.[0] === key}>
            <span className="step-number">{i + 1}</span>{label}
          </li>
        ))}
      </ol>
      {failed ? <p className="banner banner-error" role="alert">{runtime?.message}</p> : null}
      {!failed && isPickPlace && runtime != null && runtime.message !== "" && !matches ? (
        <p className="banner banner-warn" data-testid="pickplace-progress-wire-message" role="status">
          {runtime.message}
        </p>
      ) : null}
      <p className="muted">서버에서 받은 단계만 표시합니다. 새 보고가 없으면 진행을 추정하지 않습니다.</p>
    </div>
  );
}

import { FormEvent, KeyboardEvent, useRef, useState } from "react";

import {
  describeDialogReject,
  formatDialogAccepted,
  httpDialogTurns,
} from "../lib/dialogTurn";
import {
  situationTurns,
  visibleRuntime,
  type SituationDetection,
  type SituationTurn,
} from "../lib/situationLog";
import type { RuntimeSnapshot } from "../types/control";

interface ChatPanelProps {
  runtime: RuntimeSnapshot | null | undefined;
  /** 접수된 pick_and_place task_id. 없으면 진행 문장을 만들지 않는다. */
  progressTaskId: string | null;
  reject: { code?: string; text: string } | null;
  awaitingAdmission: boolean;
  detections: readonly SituationDetection[] | undefined;
  operatorToken?: string;
}

interface DialogLine {
  id: string;
  kind: "operator" | "dialog" | "reject";
  text: string;
  weight: "low" | "high";
}

/**
 * 상황 로그 + 운영자 한 줄 전송. 이 패널이 팔을 움직이지 않는다.
 * 승인 버튼을 여기 복제하지 않는다. TTS 를 호출하지 않는다.
 */
export function ChatPanel({
  runtime,
  progressTaskId,
  reject,
  awaitingAdmission,
  detections,
  operatorToken = "",
}: ChatPanelProps) {
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [dialogLines, setDialogLines] = useState<DialogLine[]>([]);
  const inFlight = useRef(false);
  const lineSeq = useRef(0);

  const observed = situationTurns({
    runtime: visibleRuntime(runtime, progressTaskId),
    reject,
    awaitingAdmission,
    detections,
  });
  const turns: Array<SituationTurn | DialogLine> = [...dialogLines, ...observed];
  const trimmed = draft.trim();
  const canSend =
    trimmed.length > 0 &&
    trimmed.length <= 2000 &&
    operatorToken.trim() !== "" &&
    !sending;

  async function send(): Promise<void> {
    const text = draft.trim();
    if (text.length < 1 || text.length > 2000) return;
    if (operatorToken.trim() === "" || inFlight.current) return;
    inFlight.current = true;
    setSending(true);
    lineSeq.current += 1;
    const operatorId = `operator:${lineSeq.current}`;
    setDialogLines((current) => [
      ...current,
      { id: operatorId, kind: "operator", text, weight: "low" },
    ]);
    setDraft("");
    try {
      const response = await httpDialogTurns.submit(text, operatorToken);
      lineSeq.current += 1;
      setDialogLines((current) => [
        ...current,
        {
          id: `dialog:${lineSeq.current}`,
          kind: "dialog",
          text: formatDialogAccepted(response),
          weight: response.intent_status === "needs_review" ? "high" : "low",
        },
      ]);
    } catch (caught: unknown) {
      const view = describeDialogReject(caught);
      lineSeq.current += 1;
      setDialogLines((current) => [
        ...current,
        {
          id: `dialog-reject:${lineSeq.current}`,
          kind: "reject",
          text: view.text,
          weight: "high",
        },
      ]);
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }

  function onCompose(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void send();
  }

  function onInputKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key !== "Enter" || event.shiftKey) return;
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    void send();
  }

  return (
    <section className="panel situation-panel" data-testid="situation-panel" aria-labelledby="situation-heading">
      <p className="plane-kicker">관측</p>
      <h2 id="situation-heading">상황</h2>

      <ol className="situation-log" role="log" aria-live="polite" data-testid="situation-log">
        {turns.length === 0 ? (
          <li className="muted" data-testid="situation-empty">
            관측 문장이 아직 없습니다.
          </li>
        ) : (
          turns.map((turn) => (
            <li
              key={turn.id}
              className="situation-turn"
              data-testid="situation-turn"
              data-kind={turn.kind}
              data-weight={turn.weight}
            >
              {turn.kind === "review" ? (
                <>
                  {turn.text}{" "}
                  <a href="#review-queue-heading">승인 큐</a>
                </>
              ) : (
                turn.text
              )}
            </li>
          ))
        )}
      </ol>

      {detections !== undefined && detections.length > 0 ? (
        <div>
          <p className="muted">관측된 검출 (읽기 전용)</p>
          <ul className="situation-chips" data-testid="situation-chips">
            {detections.map((item) => (
              <li key={item.detection_id}>
                <span className="situation-chip" data-testid="situation-chip">
                  {item.label} {item.detection_id.slice(0, 12)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      <form className="situation-compose" data-testid="situation-compose" onSubmit={onCompose}>
        <label>
          운영자 말
          <textarea
            name="utterance"
            rows={2}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onInputKeyDown}
            data-testid="situation-input"
            aria-describedby="situation-send-reason"
          />
        </label>
        <button type="submit" data-testid="situation-send" disabled={!canSend}>
          보내기
        </button>
        <p className="muted" id="situation-send-reason" data-testid="situation-send-reason">
          {sending ? "보내는 중입니다." : ""}
        </p>
      </form>
    </section>
  );
}

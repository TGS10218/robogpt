import { FormEvent, useRef, useState } from "react";

import {
  describeDialogReject,
  formatDialogAccepted,
  httpDialogTurns,
} from "../lib/dialogTurn";

interface PracticeTestCommandProps {
  operatorToken: string;
}

/**
 * 실습용 한 줄. 대화를 쌓지 않는다. RoboGPT 히스토리와 저장소를 나누다.
 */
export function PracticeTestCommand({ operatorToken }: PracticeTestCommandProps) {
  const [draft, setDraft] = useState("");
  const [last, setLast] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const inFlight = useRef(false);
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
    setLast(null);
    setDraft("");
    try {
      const response = await httpDialogTurns.submit(text, operatorToken);
      setLast(formatDialogAccepted(response));
    } catch (caught: unknown) {
      setLast(describeDialogReject(caught).text);
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void send();
  }

  return (
    <section className="panel practice-test" data-testid="practice-test-command">
      <h2>테스트 명령</h2>
      <p className="muted">한 번만 보냅니다. 이전 말은 쌓지 않습니다.</p>
      <form className="situation-compose" onSubmit={onSubmit}>
        <label>
          명령
          <textarea
            rows={2}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            data-testid="practice-test-input"
          />
        </label>
        <button type="submit" data-testid="practice-test-send" disabled={!canSend}>
          보내기
        </button>
      </form>
      {last !== null ? (
        <p data-testid="practice-test-last">{last}</p>
      ) : (
        <p className="muted" data-testid="practice-test-empty">
          아직 보낸 테스트 명령이 없습니다.
        </p>
      )}
    </section>
  );
}

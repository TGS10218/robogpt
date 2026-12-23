import { FormEvent, KeyboardEvent, useEffect, useRef } from "react";

import { displayNoticeText } from "../../lib/dialogNotice";

import type { FrozenStreamFrame } from "../../lib/streamFrame";
import type { GptConversation, GptLine } from "../../lib/gptHistory";
import type { SituationTurn } from "../../lib/situationLog";
import { SnapshotCard } from "./SnapshotCard";

export interface ChatLineView extends GptLine {
  notice?: "tier1" | "tier2";
  reasons?: string[];
}

interface ChatViewProps {
  conversations: GptConversation[];
  activeId: string;
  lines: ChatLineView[];
  frames: Record<string, FrozenStreamFrame>;
  observed: SituationTurn[];
  draft: string;
  sending: boolean;
  canSend: boolean;
  hasOperatorToken: boolean;
  listening: boolean;
  micOn: boolean;
  speechSupported: boolean;
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onRemoveConversation: (id: string) => void;
  onDraftChange: (value: string) => void;
  onSend: () => void;
  onToggleMic: () => void;
}

export function ChatView({
  conversations,
  activeId,
  lines,
  frames,
  observed,
  draft,
  sending,
  canSend,
  hasOperatorToken,
  listening,
  micOn,
  speechSupported,
  onSelectConversation,
  onNewConversation,
  onRemoveConversation,
  onDraftChange,
  onSend,
  onToggleMic,
}: ChatViewProps) {
  function onCompose(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    onSend();
  }

  function onInputKeyDown(event: KeyboardEvent<HTMLTextAreaElement>): void {
    if (event.key !== "Enter" || event.shiftKey) return;
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    onSend();
  }

  const empty = lines.length === 0 && observed.length === 0;
  const threadRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    const node = threadRef.current;
    if (node == null) {
      return;
    }
    node.scrollTop = node.scrollHeight;
  }, [lines, observed, frames]);

  return (
    <div className="gpt-shell" data-testid="gpt-shell">
      <aside className="gpt-sidebar" data-testid="gpt-sidebar">
        <button type="button" data-testid="gpt-new" onClick={onNewConversation}>
          새 대화
        </button>
        <ul className="gpt-history">
          {conversations.map((item) => (
            <li key={item.id} className="gpt-history-row">
              <button
                type="button"
                data-testid="gpt-history-item"
                data-active={item.id === activeId ? "true" : "false"}
                onClick={() => onSelectConversation(item.id)}
              >
                {item.title}
              </button>
              <button
                type="button"
                className="gpt-history-delete"
                data-testid="gpt-history-delete"
                aria-label={`${item.title} 삭제`}
                onClick={() => onRemoveConversation(item.id)}
              >
                삭제
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <section className="gpt-main" aria-labelledby="gpt-heading">
        <header className="gpt-control-head">
          <h2 id="gpt-heading">RoboGPT 대화형 로봇 제어 센터</h2>
          <p
            className="gpt-control-badge"
            data-testid="gpt-control-badge"
            data-token-ready={hasOperatorToken ? "true" : "false"}
          >
            {hasOperatorToken ? "운영자 토큰 입력됨" : "운영자 토큰을 입력하세요"}
          </p>
          <p className="muted">
            파지·홈 이동·정지를 요청할 수 있습니다. 실행 여부는 응답과 로봇 관측을 확인하세요.
          </p>
        </header>
        <ol
          className="gpt-thread"
          role="log"
          aria-live="polite"
          data-testid="gpt-thread"
          ref={threadRef}
        >
          {empty ? (
            <li className="muted" data-testid="gpt-empty">
              대화를 시작하십시오.
            </li>
          ) : (
            <>
              {lines.map((line) => {
                const frozen = frames[line.id];
                return (
                <li
                  key={line.id}
                  className="gpt-line"
                  data-testid="gpt-line"
                  data-role={line.role}
                  data-notice={line.notice ?? ""}
                >
                  <span className="gpt-line-role">{line.role === "operator" ? "운영자" : "RoboGPT"}</span>
                  {frozen != null ? (
                    <SnapshotCard imageSrc={frozen.dataUrl} box={frozen.box} />
                  ) : null}
                  <p
                    className="gpt-line-text"
                    data-testid={line.notice != null ? `gpt-notice-${line.notice}` : undefined}
                    data-notice={line.notice ?? ""}
                  >
                    {displayNoticeText(line.text, line.notice)}
                  </p>
                  {line.reasons != null && line.reasons.length > 0
                    ? line.reasons.map((reason) => (
                        <p key={reason} className="gpt-line-text" data-notice="tier2" data-testid="gpt-notice-tier2">
                          {reason}
                        </p>
                      ))
                    : null}
                </li>
                );
              })}
              {observed.map((turn) => (
                <li
                  key={turn.id}
                  className="gpt-line"
                  data-testid="gpt-observed"
                  data-role="assistant"
                  data-notice={turn.weight === "high" ? "tier1" : "tier2"}
                >
                  <p
                    className="gpt-line-text"
                    data-testid={turn.weight === "high" ? "gpt-notice-tier1" : "gpt-notice-tier2"}
                    data-notice={turn.weight === "high" ? "tier1" : "tier2"}
                  >
                    {displayNoticeText(turn.text, turn.weight === "high" ? "tier1" : "tier2")}
                  </p>
                </li>
              ))}
            </>
          )}
        </ol>
        <form
          className="situation-compose gpt-compose"
          data-testid="gpt-compose"
          data-listening={listening ? "true" : "false"}
          onSubmit={onCompose}
        >
          {listening ? (
            <p className="gpt-listen-badge" data-testid="gpt-listen-badge">
              [ 🔴 듣고 있습니다... ]
            </p>
          ) : null}
          <label>
            운영자 말
            <textarea
              rows={2}
              value={draft}
              onChange={(event) => onDraftChange(event.target.value)}
              onKeyDown={onInputKeyDown}
              data-testid="gpt-input"
              aria-describedby="gpt-send-reason"
            />
          </label>
          <div className="gpt-compose-actions">
            <button
              type="button"
              className="gpt-mic"
              data-testid="gpt-mic"
              aria-label="음성 입력"
              aria-pressed={micOn}
              disabled={!speechSupported}
              title={speechSupported ? "마이크" : "이 브라우저는 음성 인식을 지원하지 않습니다"}
              onClick={onToggleMic}
            >
              🎙️
            </button>
            <button type="submit" data-testid="gpt-send" disabled={!canSend}>
              보내기
            </button>
          </div>
          <p className="muted" id="gpt-send-reason" data-testid="gpt-send-reason">
            {sending ? "보내는 중입니다." : ""}
          </p>
        </form>
      </section>
    </div>
  );
}

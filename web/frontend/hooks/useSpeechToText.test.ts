import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useSpeechToText, type SpeechRecognitionLike } from "./useSpeechToText";

class FakeRecognition implements SpeechRecognitionLike {
  lang = "";
  continuous = false;
  interimResults = false;
  onresult: SpeechRecognitionLike["onresult"] = null;
  onend: SpeechRecognitionLike["onend"] = null;
  onerror: SpeechRecognitionLike["onerror"] = null;
  start = vi.fn();
  stop = vi.fn();
  abort = vi.fn();

  emit(transcript: string, isFinal: boolean): void {
    this.onresult?.({
      resultIndex: 0,
      results: [{ isFinal, length: 1, 0: { transcript } }],
    });
  }
}

describe("useSpeechToText", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("어이 로보 뒤 명령을 onCommand 로 넘긴다", () => {
    const rec = new FakeRecognition();
    vi.stubGlobal(
      "webkitSpeechRecognition",
      vi.fn(function WebkitSpeechRecognition() {
        return rec;
      }),
    );
    const onCommand = vi.fn();
    const onPreview = vi.fn();
    const { result } = renderHook(() => useSpeechToText({ onCommand, onPreview }));
    expect(rec.lang).toBe("ko-KR");
    expect(rec.continuous).toBe(true);
    expect(rec.interimResults).toBe(true);
    act(() => {
      rec.emit("어이 로보, 파란 펜", false);
    });
    expect(result.current.listening).toBe(true);
    expect(onPreview).toHaveBeenCalledWith("파란 펜");
    expect(onCommand).not.toHaveBeenCalled();
    act(() => {
      rec.emit("어이 로보, 파란 펜 집어줘", true);
    });
    expect(onCommand).toHaveBeenCalledWith("파란 펜 집어줘");
  });

  it("호출만 있으면 다음 최종 전사를 명령으로 받는다", () => {
    const rec = new FakeRecognition();
    vi.stubGlobal(
      "webkitSpeechRecognition",
      vi.fn(function WebkitSpeechRecognition() {
        return rec;
      }),
    );
    const onCommand = vi.fn();
    renderHook(() => useSpeechToText({ onCommand }));
    act(() => {
      rec.emit("로보야", true);
    });
    expect(onCommand).not.toHaveBeenCalled();
    act(() => {
      rec.emit("홈으로 가줘", true);
    });
    expect(onCommand).toHaveBeenCalledWith("홈으로 가줘");
  });
});

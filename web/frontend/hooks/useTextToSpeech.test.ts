import { afterEach, describe, expect, it, vi } from "vitest";

import { speakKorean } from "./useTextToSpeech";

describe("speakKorean", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("한국어 발화를 만들고 이전 말을 취소한다", () => {
    const speak = vi.fn();
    const cancel = vi.fn();
    class FakeUtterance {
      lang = "";
      constructor(public text: string) {}
    }
    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    vi.stubGlobal("speechSynthesis", { speak, cancel });
    speakKorean("**완료**");
    expect(cancel).toHaveBeenCalledTimes(1);
    expect(speak).toHaveBeenCalledTimes(1);
    const uttered = speak.mock.calls[0]?.[0] as FakeUtterance;
    expect(uttered.text).toBe("완료");
    expect(uttered.lang).toBe("ko-KR");
  });

  it("빈 문장은 말하지 않는다", () => {
    const speak = vi.fn();
    vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() });
    speakKorean("   ");
    expect(speak).not.toHaveBeenCalled();
  });
});

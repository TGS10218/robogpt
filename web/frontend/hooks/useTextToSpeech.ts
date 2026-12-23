/**
 * 1티어 안내만 한국어로 읽는다. 2티어는 호출하지 않는다.
 * 새 HTTP 필드가 아니다 — `window.speechSynthesis` 만 쓴다.
 */

import { useCallback } from "react";

import { ttsPlainText } from "../lib/dialogNotice";

export function speakKorean(text: string): void {
  const spoken = ttsPlainText(text);
  if (spoken == null || typeof window === "undefined") {
    return;
  }
  const synth = window.speechSynthesis;
  if (synth == null) {
    return;
  }
  const Utterance = window.SpeechSynthesisUtterance;
  if (typeof Utterance !== "function") {
    return;
  }
  const utterance = new Utterance(spoken);
  utterance.lang = "ko-KR";
  synth.cancel();
  synth.speak(utterance);
}

export function cancelSpeech(): void {
  if (typeof window === "undefined" || window.speechSynthesis == null) {
    return;
  }
  window.speechSynthesis.cancel();
}

export function useTextToSpeech(): {
  speak: (text: string) => void;
  cancel: () => void;
} {
  const speak = useCallback((text: string) => {
    speakKorean(text);
  }, []);
  const cancel = useCallback(() => {
    cancelSpeech();
  }, []);
  return { speak, cancel };
}

/**
 * 브라우저 SpeechRecognition. 웨이크 워드 뒤에 붙은 명령을 onCommand 로 넘긴다.
 * 오디오 바이트를 서버에 보내지 않는다. POST 본문은 여전히 `{ text }` 다.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { parseWakeUtterance } from "../lib/wakeWord";

const CAPTURE_MS = 8_000;

export interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: SpeechRecognitionResultEventLike) => void) | null;
  onend: (() => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

export interface SpeechRecognitionResultEventLike {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    length: number;
    0: { transcript: string };
  }>;
}

type RecognitionCtor = new () => SpeechRecognitionLike;

export function speechRecognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const holder = window as Window & {
    SpeechRecognition?: RecognitionCtor;
    webkitSpeechRecognition?: RecognitionCtor;
  };
  return holder.SpeechRecognition ?? holder.webkitSpeechRecognition ?? null;
}

type CaptureMode = "armed" | "capturing" | "manual";

export interface UseSpeechToTextOptions {
  enabled?: boolean;
  onCommand: (text: string) => void;
  /** 웨이크·수동 듣기 중 입력창에 채울 중간 전사. */
  onPreview?: (text: string) => void;
}

export function useSpeechToText({
  enabled = true,
  onCommand,
  onPreview,
}: UseSpeechToTextOptions): {
  supported: boolean;
  listening: boolean;
  manual: boolean;
  toggleManual: () => void;
} {
  const Ctor = speechRecognitionCtor();
  const supported = Ctor !== null;
  const [manual, setManual] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [interimWake, setInterimWake] = useState(false);
  const modeRef = useRef<CaptureMode>("armed");
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const onCommandRef = useRef(onCommand);
  const onPreviewRef = useRef(onPreview);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSubmittedRef = useRef("");

  onCommandRef.current = onCommand;
  onPreviewRef.current = onPreview;

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const armCaptureTimer = useCallback(() => {
    clearTimer();
    timerRef.current = setTimeout(() => {
      modeRef.current = modeRef.current === "manual" ? "manual" : "armed";
      setCapturing(false);
      setInterimWake(false);
    }, CAPTURE_MS);
  }, [clearTimer]);

  const submitCommand = useCallback(
    (text: string) => {
      const command = text.trim();
      if (command.length < 1 || command === lastSubmittedRef.current) {
        return;
      }
      lastSubmittedRef.current = command;
      window.setTimeout(() => {
        if (lastSubmittedRef.current === command) {
          lastSubmittedRef.current = "";
        }
      }, 750);
      clearTimer();
      if (modeRef.current !== "manual") {
        modeRef.current = "armed";
        setCapturing(false);
      }
      setInterimWake(false);
      onPreviewRef.current?.(command);
      onCommandRef.current(command);
    },
    [clearTimer],
  );

  useEffect(() => {
    if (!enabled || Ctor == null) {
      return;
    }
    let stopped = false;
    const rec = new Ctor();
    rec.lang = "ko-KR";
    rec.continuous = true;
    rec.interimResults = true;
    recRef.current = rec;

    rec.onresult = (event) => {
      const last = event.results[event.results.length - 1];
      if (last == null) {
        return;
      }
      const transcript = last[0]?.transcript ?? "";
      const parsed = parseWakeUtterance(transcript);
      if (!last.isFinal) {
        if (parsed.woke || modeRef.current === "capturing" || modeRef.current === "manual") {
          setInterimWake(true);
          if (modeRef.current === "manual") {
            onPreviewRef.current?.(parsed.woke ? parsed.command : transcript.trim());
          } else if (parsed.woke) {
            onPreviewRef.current?.(parsed.command);
          } else if (modeRef.current === "capturing") {
            onPreviewRef.current?.(transcript.trim());
          }
        }
        return;
      }
      if (modeRef.current === "manual") {
        const command = parsed.woke ? parsed.command : transcript.trim();
        if (command.length > 0) {
          submitCommand(command);
        }
        return;
      }
      if (modeRef.current === "capturing") {
        const command = parsed.woke ? parsed.command : transcript.trim();
        if (command.length > 0) {
          submitCommand(command);
        }
        return;
      }
      if (!parsed.woke) {
        setInterimWake(false);
        return;
      }
      if (parsed.command.length > 0) {
        submitCommand(parsed.command);
        return;
      }
      modeRef.current = "capturing";
      setCapturing(true);
      setInterimWake(true);
      armCaptureTimer();
    };

    rec.onerror = () => {
      /* no-speech · aborted 는 연속 청취를 끝내지 않는다. */
    };

    rec.onend = () => {
      if (stopped) {
        return;
      }
      try {
        rec.start();
      } catch {
        /* already started */
      }
    };

    try {
      rec.start();
    } catch {
      /* ctor 없는 환경 */
    }

    return () => {
      stopped = true;
      clearTimer();
      rec.onresult = null;
      rec.onend = null;
      rec.onerror = null;
      recRef.current = null;
      try {
        rec.abort();
      } catch {
        /* ignore */
      }
    };
  }, [Ctor, enabled, armCaptureTimer, clearTimer, submitCommand]);

  const toggleManual = useCallback(() => {
    setManual((current) => {
      const next = !current;
      modeRef.current = next ? "manual" : "armed";
      if (!next) {
        setCapturing(false);
        setInterimWake(false);
        clearTimer();
      }
      return next;
    });
  }, [clearTimer]);

  return {
    supported,
    listening: manual || capturing || interimWake,
    manual,
    toggleManual,
  };
}

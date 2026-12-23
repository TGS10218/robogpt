/**
 * 브라우저 STT 전사에서 웨이크 워드를 가른다. 서버 DTO 가 아니다.
 *
 * 정규식은 지시 규격:
 * `/(어이\s*로보|로보야|헤이\s*로보)[,\s]*(.*)/i`
 * 한 호흡("어이 로보, 파란 펜 집어줘")이면 앞 호출어를 떼고 나머지가 명령이다.
 */

export const WAKE_UTTERANCE_RE = /(어이\s*로보|로보야|헤이\s*로보)[,\s]*(.*)/i;

export interface WakeParse {
  woke: boolean;
  command: string;
}

export function parseWakeUtterance(transcript: string): WakeParse {
  const trimmed = transcript.trim();
  if (trimmed.length === 0) {
    return { woke: false, command: "" };
  }
  const match = trimmed.match(WAKE_UTTERANCE_RE);
  if (match == null) {
    return { woke: false, command: "" };
  }
  return { woke: true, command: (match[2] ?? "").trim() };
}

import { useEffect, useState } from "react";

/**
 * 관측 나이를 1초마다 다시 그립니다. 값이 안 와도 **나이는 계속 자라야** 합니다 —
 * 화면이 어제 값을 「연결됨」으로 14.4시간 보여준 사고가 그래서 났습니다.
 */
export function useNow(intervalMs = 1_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return now;
}

/**
 * POST /api/stream-session 쿠키. 쿼리 티켓을 만들지 않는다.
 */

import { useCallback, useEffect, useState } from "react";

import { apiRequest } from "../lib/api";
import type { StreamSessionResponse } from "../types/control";

export function useStreamSession(operatorToken: string): {
  ready: boolean;
  generation: number;
  retry: () => void;
} {
  const [ready, setReady] = useState(false);
  const [generation, setGeneration] = useState(0);

  const retry = useCallback(() => {
    if (operatorToken.trim() === "") {
      setReady(false);
      return;
    }
    void (async () => {
      try {
        await apiRequest<StreamSessionResponse>("/api/stream-session", {
          method: "POST",
          token: operatorToken,
          credentials: "include",
        });
        setReady(true);
        setGeneration((current) => current + 1);
      } catch {
        setReady(false);
      }
    })();
  }, [operatorToken]);

  useEffect(() => {
    retry();
  }, [retry]);

  return { ready, generation, retry };
}

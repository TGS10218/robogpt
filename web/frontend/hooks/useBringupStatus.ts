import { useCallback, useEffect, useState } from "react";

import type { BringupStatus } from "@shared/types";
import { apiRequest } from "../lib/api";
import { BRINGUP_PATH, type BringupProbe } from "../lib/bringup";

/**
 * GET /api/bringup. 관측이지 last POST가 아니다.
 */
export function useBringupStatus(viewToken: string, intervalMs = 2_000): {
  probe: BringupProbe;
  refresh: () => Promise<void>;
} {
  const [probe, setProbe] = useState<BringupProbe>({ status: "unread" });

  const refresh = useCallback(async () => {
    if (viewToken === "") {
      setProbe({ status: "unread" });
      return;
    }
    try {
      const snapshot = await apiRequest<BringupStatus>(BRINGUP_PATH, { viewToken });
      setProbe({ status: "ok", snapshot });
    } catch (caught: unknown) {
      setProbe({
        status: "error",
        detail: caught instanceof Error ? caught.message : "GET /api/bringup failed",
      });
    }
  }, [viewToken]);

  useEffect(() => {
    let stopped = false;

    async function tick(): Promise<void> {
      if (stopped) return;
      await refresh();
    }

    void tick();
    const timer = setInterval(() => {
      void tick();
    }, intervalMs);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [intervalMs, refresh]);

  return { probe, refresh };
}

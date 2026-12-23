import { useEffect, useState } from "react";

import { API, type HealthResponse } from "@shared/types";
import { apiRequest } from "../lib/api";
import type { HealthProbe } from "../lib/observationLive";

/**
 * GET /api/health. 무인증. 노드 목록이 아니다.
 */
export function useApiHealth(intervalMs = 2_000): HealthProbe {
  const [probe, setProbe] = useState<HealthProbe>({ status: "unread" });

  useEffect(() => {
    let stopped = false;

    async function tick(): Promise<void> {
      try {
        const body = await apiRequest<HealthResponse>(API.health);
        if (!stopped) {
          setProbe(body.ok === true ? { status: "up" } : { status: "down", detail: "ok is not true" });
        }
      } catch (caught: unknown) {
        if (!stopped) {
          setProbe({
            status: "down",
            detail: caught instanceof Error ? caught.message : "GET /api/health failed",
          });
        }
      }
    }

    void tick();
    const timer = setInterval(() => {
      void tick();
    }, intervalMs);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [intervalMs]);

  return probe;
}

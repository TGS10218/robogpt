import { useEffect, useState } from "react";

import { ROBOT_SNAPSHOT_THRESHOLDS } from "../lib/stalenessPolicy";
import { operatorTelemetryLock } from "../lib/telemetry";
import {
  effectiveTokens,
  readTokenSettings,
  storeTokenSettings,
  type TokenSettings,
} from "../lib/tokens";
import { useNow } from "./useNow";
import { useTelemetry } from "./useTelemetry";

export function useOperatorSession() {
  const [settings, setSettingsState] = useState<TokenSettings>({
    operatorToken: "",
    viewToken: "",
    operatorEnabled: false,
    viewEnabled: false,
  });
  const [ready, setReady] = useState(false);
  const telemetry = useTelemetry({ enabled: ready });
  const now = useNow();

  useEffect(() => {
    setSettingsState(readTokenSettings());
    setReady(true);
  }, []);

  function setSettings(next: TokenSettings): void {
    setSettingsState(next);
    storeTokenSettings(next);
  }

  const tokens = effectiveTokens(settings);
  const robot = telemetry.telemetry?.robot;
  const runtime = telemetry.telemetry?.runtime;
  const detections = telemetry.telemetry?.detections;
  const telemetryStale = operatorTelemetryLock({
    wsState: telemetry.state,
    robotLink: robot?.link,
    lastPacketAt: telemetry.lastPacketAt,
    connectedAt: telemetry.connectedAt,
    now,
    gapMs: ROBOT_SNAPSHOT_THRESHOLDS.agingMs,
  });

  return {
    settings,
    setSettings,
    tokens,
    ready,
    telemetry,
    now,
    robot,
    runtime,
    detections,
    telemetryStale,
  };
}

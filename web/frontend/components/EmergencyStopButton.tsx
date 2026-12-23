import { useRef, useState } from "react";

import { apiRequest } from "../lib/api";
import type { RobotCommandResponse } from "../types/control";

interface EmergencyStopButtonProps {
  operatorToken: string;
  compact?: boolean;
  testId?: string;
}

/**
 * `kind=emergency_stop`. 관측 스냅샷이 없어도 잠그지 않는다(commandGate와 같음).
 * 실습 페이지 안에 둔다. 메뉴 옆에 두지 않는다.
 */
export function EmergencyStopButton({
  operatorToken,
  compact = false,
  testId = "command-emergency-stop",
}: EmergencyStopButtonProps) {
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);

  async function send(): Promise<void> {
    if (inFlight.current) {
      return;
    }
    inFlight.current = true;
    setBusy(true);
    try {
      await apiRequest<RobotCommandResponse>("/api/robot/commands", {
        method: "POST",
        token: operatorToken,
        body: { command_id: crypto.randomUUID(), kind: "emergency_stop" },
      });
    } catch {
      return;
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      className={compact ? "danger app-nav-estop" : "danger"}
      data-testid={testId}
      aria-label="강제 정지"
      disabled={busy}
      onClick={() => {
        void send();
      }}
    >
      강제 정지
    </button>
  );
}

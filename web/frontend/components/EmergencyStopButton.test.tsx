import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EmergencyStopButton } from "./EmergencyStopButton";
import { installFetchHarness } from "../test/fetchHarness";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("EmergencyStopButton", () => {
  it("본문은 kind emergency_stop 만 보낸다", async () => {
    const http = installFetchHarness();
    render(<EmergencyStopButton operatorToken="op" compact testId="nav-emergency-stop" />);
    await userEvent.click(screen.getByTestId("nav-emergency-stop"));
    const posted = http.calls.find((call) => call.url === "/api/robot/commands");
    expect(posted?.init?.method).toBe("POST");
    const body = JSON.parse(String(posted?.init?.body)) as { kind: string };
    expect(body.kind).toBe("emergency_stop");
    expect(body).not.toHaveProperty("axis");
    await act(async () => {
      http.respond("/api/robot/commands", 200, {
        ok: true,
        command_id: "cmd-1",
        message: "ok",
      });
    });
  });
});

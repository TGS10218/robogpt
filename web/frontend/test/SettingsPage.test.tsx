import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import SettingsPage from "../pages/settings";
import { useTelemetry, type UseTelemetryResult } from "../hooks/useTelemetry";
import { storeTokens } from "../lib/tokens";

vi.mock("../hooks/useTelemetry", () => ({ useTelemetry: vi.fn() }));

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  storeTokens({ operatorToken: "op", viewToken: "view" });
  const observed: UseTelemetryResult = {
    state: "disconnected",
    isConnected: false,
    lastRevision: null,
    lastPacketAt: null,
    connectedAt: null,
    authRejected: false,
    telemetry: null,
  };
  vi.mocked(useTelemetry).mockImplementation(() => observed);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SettingsPage", () => {
  it("토큰 폼만 있고 정지는 없다", () => {
    render(<SettingsPage />);
    expect(screen.getByTestId("nav-settings")).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("token-panel")).toBeInTheDocument();
    expect(screen.getByTestId("token-toggles")).toBeInTheDocument();
    expect(screen.getByTestId("token-inputs")).toBeInTheDocument();
    expect(screen.queryByTestId("runtime-stop")).not.toBeInTheDocument();
    expect(screen.queryByTestId("nav-emergency-stop")).not.toBeInTheDocument();
    expect(screen.queryByTestId("command-emergency-stop")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pickplace-start")).not.toBeInTheDocument();
  });
});

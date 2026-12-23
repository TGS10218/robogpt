import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BringupPanel } from "./BringupPanel";
import { installFetchHarness } from "../test/fetchHarness";
import type { BringupProbe } from "../lib/bringup";

afterEach(() => {
  vi.unstubAllGlobals();
});

const composeDown: BringupProbe = {
  status: "ok",
  snapshot: {
    running: false,
    managed: true,
    container_running: false,
    detail: "compose robot-driver is stopped",
  },
};

const hostOwned: BringupProbe = {
  status: "ok",
  snapshot: {
    running: true,
    managed: false,
    container_running: null,
    detail: "host bringup is answering",
  },
};

describe("BringupPanel", () => {
  it("shows GET fields and does not treat last POST as the link", () => {
    render(
      <BringupPanel operatorToken="op" probe={hostOwned} onObserved={async () => undefined} />,
    );
    expect(screen.getByTestId("bringup-running")).toHaveTextContent("연결됨");
    expect(screen.getByTestId("bringup-managed")).toHaveTextContent("호스트");
    expect(screen.getByTestId("bringup-container")).toHaveTextContent("없음");
    expect(screen.getByTestId("bringup-detail")).toHaveTextContent("host bringup is answering");
    expect(screen.getByTestId("bringup-on")).toBeDisabled();
    expect(screen.getByTestId("bringup-off")).toBeDisabled();
  });

  it("POSTs action only when compose can start", async () => {
    const http = installFetchHarness();
    const onObserved = vi.fn(async () => undefined);
    render(<BringupPanel operatorToken="op" probe={composeDown} onObserved={onObserved} />);
    expect(screen.getByTestId("bringup-on")).toBeEnabled();
    expect(screen.getByTestId("bringup-off")).toBeDisabled();
    await userEvent.click(screen.getByTestId("bringup-on"));
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === "/api/bringup" && call.init?.method === "POST")).toBe(
        true,
      );
    });
    const posted = http.calls.find((call) => call.init?.method === "POST");
    expect(posted?.init?.body).toBe(JSON.stringify({ action: "on" }));
    http.respond("/api/bringup", 200, { ok: true, action: "on", message: "robot-driver started" });
    await waitFor(() => {
      expect(onObserved).toHaveBeenCalled();
    });
  });
});

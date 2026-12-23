import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useTelemetry } from "./useTelemetry";
import { storeTokens } from "../lib/tokens";
import { FakeWebSocket } from "../test/fakeWebSocket";

const idleRuntime = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 0,
};

describe("useTelemetry", () => {
  afterEach(() => {
    vi.useRealTimers();
    FakeWebSocket.reset();
    window.sessionStorage.clear();
    window.localStorage.clear();
  });

  it("sends the stored view token as the first frame after open, never in the URL", () => {
    storeTokens({ operatorToken: "", viewToken: "view-secret" });
    renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );
    expect(FakeWebSocket.latest().url).not.toContain("view-secret");
    expect(FakeWebSocket.latest().sent).toEqual([]);

    act(() => {
      FakeWebSocket.latest().open();
    });
    expect(FakeWebSocket.latest().sent).toEqual([
      JSON.stringify({ type: "auth", view_token: "view-secret" }),
    ]);
  });

  it("sends type auth with no token fields when none are stored", () => {
    renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );
    act(() => {
      FakeWebSocket.latest().open();
    });
    expect(FakeWebSocket.latest().sent).toEqual([JSON.stringify({ type: "auth" })]);
  });

  it("connects without a subprotocol, keeps the latest revision, and drops stale packets", () => {
    const { result } = renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );

    expect(result.current.state).toBe("connecting");
    expect(result.current.isConnected).toBe(false);
    expect(FakeWebSocket.latest().protocols).toBeUndefined();

    act(() => {
      FakeWebSocket.latest().open();
    });
    expect(result.current.state).toBe("connected");
    expect(result.current.isConnected).toBe(true);

    act(() => {
      FakeWebSocket.latest().deliver({ revision: 2, runtime: { ...idleRuntime, status: "idle" } });
    });
    expect(result.current.lastRevision).toBe(2);
    expect(result.current.telemetry?.runtime?.status).toBe("idle");

    act(() => {
      FakeWebSocket.latest().deliver({
        revision: 2,
        runtime: { ...idleRuntime, status: "running" },
      });
      FakeWebSocket.latest().deliver({
        revision: 1,
        runtime: { ...idleRuntime, status: "failed" },
      });
    });
    expect(result.current.lastRevision).toBe(2);
    expect(result.current.telemetry?.runtime?.status).toBe("idle");

    act(() => {
      FakeWebSocket.latest().deliver({
        revision: 3,
        runtime: { ...idleRuntime, status: "running" },
      });
    });
    expect(result.current.lastRevision).toBe(3);
    expect(result.current.telemetry?.runtime?.status).toBe("running");
  });

  it("reconnects with exponential backoff after a disconnect", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );

    act(() => {
      FakeWebSocket.latest().open();
      FakeWebSocket.latest().remoteClose();
    });
    expect(result.current.state).toBe("disconnected");
    expect(FakeWebSocket.instances).toHaveLength(1);

    act(() => {
      vi.advanceTimersByTime(499);
    });
    expect(FakeWebSocket.instances).toHaveLength(1);

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(result.current.state).toBe("connecting");
    expect(FakeWebSocket.instances).toHaveLength(2);
    act(() => {
      FakeWebSocket.latest().open();
    });
    expect(FakeWebSocket.latest().sent).toEqual([JSON.stringify({ type: "auth" })]);
  });

  it("marks leftover robot.link disconnected when the socket closes", () => {
    const { result } = renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );
    act(() => {
      FakeWebSocket.latest().open();
      FakeWebSocket.latest().deliver({
        revision: 1,
        runtime: idleRuntime,
        robot: {
          link: "connected",
          motion: "idle",
          robot_state: null,
          tcp_mm_deg: null,
          joints_deg: null,
          observed_at: null,
          revision: 1,
          detail: "",
        },
      });
    });
    expect(result.current.telemetry?.robot?.link).toBe("connected");
    act(() => {
      FakeWebSocket.latest().remoteClose();
    });
    expect(result.current.state).toBe("disconnected");
    expect(result.current.telemetry?.robot?.link).toBe("disconnected");
    expect(result.current.telemetry?.runtime?.status).toBe("idle");
  });

  it("stops reconnecting on 1008 and surfaces an auth error", () => {
    vi.useFakeTimers();
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { result } = renderHook(() =>
      useTelemetry({
        socketFactory: FakeWebSocket,
        url: "ws://localhost:3000/api/ws/telemetry",
      }),
    );
    act(() => {
      FakeWebSocket.latest().open();
      FakeWebSocket.latest().remoteClose(1008);
    });
    expect(result.current.authRejected).toBe(true);
    expect(result.current.state).toBe("error");
    expect(error).toHaveBeenCalledWith("인증 오류", 1008);
    act(() => {
      vi.advanceTimersByTime(8_000);
    });
    expect(FakeWebSocket.instances).toHaveLength(1);
    error.mockRestore();
  });
});

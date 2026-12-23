import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RuntimeStopPanel } from "./RuntimeStopPanel";
import type { RuntimeSnapshot } from "../types/control";

const NOW = Date.parse("2026-09-08T12:00:00.000Z");
const FRESH = "2026-09-08T11:59:59.000Z";
const FROZEN = "2026-09-07T21:36:00.000Z";
const T = { agingMs: 2_000, staleMs: 10_000 };

beforeEach(() => {
  // stop() 은 now prop 이 아니라 Date.now() 로 나이를 잰다. 벽시계가 FRESH+10s 를
  // 넘기면 이 파일이 안 바뀌어도 4건이 unknown_control_state 가 된다 (12:00:09Z 실측).
  vi.spyOn(Date, "now").mockReturnValue(NOW);
});

function runtime(status: string): RuntimeSnapshot {
  return { status, task_id: null, step: null, message: "", revision: 1 };
}

function mockFetch(ok: boolean, status = ok ? 200 : 503) {
  const fn = vi.fn().mockResolvedValue({
    ok,
    status,
    json: () => Promise.resolve(ok ? {} : { code: "stop_failed", message: "정지 못 함" }),
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function panel(props: Partial<Parameters<typeof RuntimeStopPanel>[0]> = {}) {
  return (
    <RuntimeStopPanel
      operatorToken="OP-SECRET-XYZ"
      runtime={runtime("running")}
      observedAt={FRESH}
      now={NOW}
      thresholds={T}
      {...props}
    />
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("RuntimeStopPanel", () => {
  it("「비상정지」라는 말을 쓰지 않는다 (SOP §5-4)", () => {
    render(panel());
    expect(screen.getByTestId("runtime-stop").textContent).not.toContain("비상정지");
  });

  it("빨간 물리 버튼 표기가 상시 있다", () => {
    render(panel());
    const notice = screen.getByTestId("physical-estop-notice");
    expect(notice).toBeInTheDocument();
    expect(notice.textContent).toContain("빨간 물리 버튼");
  });

  it("런타임 상태와 무관하게 정지 버튼은 잠기지 않는다", () => {
    for (const status of ["idle", "running", "stopping", "failed"]) {
      const { unmount } = render(panel({ runtime: runtime(status) }));
      expect(screen.getByTestId("runtime-stop")).toBeEnabled();
      unmount();
    }
  });

  it("관측을 못 읽어도 정지 버튼은 살아 있다 — 고장 나 보일 때가 필요한 때다", () => {
    render(panel({ runtime: null, observedAt: null }));
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
  });

  it("200 응답만으로 「정지됨」을 보여 주지 않는다", async () => {
    mockFetch(true);
    render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));

    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "pending");
    });
    expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-settled", "false");
  });

  it("관측이 대기로 바뀌어야 정지 완료가 된다", async () => {
    mockFetch(true);
    const { rerender } = render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));
    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "pending");
    });

    rerender(panel({ runtime: runtime("idle") }));

    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "stopped");
    });
    expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-settled", "true");
  });

  it("이미 대기 상태였으면 성공으로 본다 (멱등)", async () => {
    mockFetch(true);
    render(panel({ runtime: runtime("idle") }));

    await userEvent.click(screen.getByTestId("runtime-stop"));

    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "already_idle");
    });
  });

  it("관측이 오래됐으면 already_idle 이 아니라 제어 상태 불명이다", async () => {
    mockFetch(true);
    render(panel({ runtime: runtime("idle"), observedAt: FROZEN }));

    await userEvent.click(screen.getByTestId("runtime-stop"));

    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute(
        "data-outcome",
        "unknown_control_state",
      );
    });
    expect(screen.getByTestId("stop-outcome-action").textContent).toContain("물리 버튼");
  });

  it("정지 실패 시 화면을 평상 상태로 되돌리지 않고 재시도를 준다", async () => {
    mockFetch(false);
    render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));

    await waitFor(() => {
      expect(screen.getByTestId("stop-error")).toBeInTheDocument();
    });
    expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "failed");
    expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-settled", "false");
    expect(screen.getByTestId("stop-retry")).toBeEnabled();
    // 오류 세부정보를 삼키지 않는다.
    expect(screen.getByTestId("stop-error").textContent).toContain("503");
  });

  it("재시도가 실제로 다시 보낸다", async () => {
    const fetchMock = mockFetch(false);
    render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));
    await waitFor(() => expect(screen.getByTestId("stop-retry")).toBeInTheDocument());
    await userEvent.click(screen.getByTestId("stop-retry"));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it("같은 요청이 나가 있는 동안 중복 전송하지 않는다", async () => {
    let release: (value: unknown) => void = () => {};
    const pending = new Promise((resolve) => {
      release = resolve;
    });
    const fetchMock = vi.fn().mockReturnValue(
      pending.then(() => ({ ok: true, status: 200, json: () => Promise.resolve({}) })),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(panel());

    const button = screen.getByTestId("runtime-stop");
    await userEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    await userEvent.click(button);
    await userEvent.click(button);

    expect(fetchMock).toHaveBeenCalledTimes(1);

    release(null);
    await waitFor(() => expect(button).toBeEnabled());
  });

  it("운영자 토큰을 헤더로만 보낸다 — 주소에 붙이지 않는다", async () => {
    const fetchMock = mockFetch(true);
    render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));

    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/runtime/stop");
    expect(String(url)).not.toContain("OP-SECRET-XYZ");
    expect(init.headers["X-Operator-Token"]).toBe("OP-SECRET-XYZ");
  });
  it("컴팩트 모드는 전면 패널 문장을 접지 않고 한 줄로 줄인다", () => {
    render(panel({ compact: true }));
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
    expect(screen.getByTestId("physical-estop-notice").textContent).toContain("빨간 물리 버튼");
    expect(screen.queryByTestId("stop-scope")).not.toBeInTheDocument();
  });

  it("이 패널이 말하는 것이 런타임이지 팔이 아님을 밝힌다", () => {
    // ADR 0005 W3: 「팔이 섰는가」의 관측원은 /dsr01/joint_states 의 position
    // 변화이고 스냅샷의 motion 은 명시 기각됐다. 섞으면 「멈춤 확인」이 엉뚱한
    // 것에 묶인다.
    render(panel());

    const scope = screen.getByTestId("stop-scope");
    expect(scope.textContent).toContain("런타임");
    expect(scope.textContent).toContain("관절 위치");
  });

  it("정지 확인 문구가 팔까지 섰다고 말하지 않는다", async () => {
    mockFetch(true);
    const { rerender } = render(panel());

    await userEvent.click(screen.getByTestId("runtime-stop"));
    rerender(panel({ runtime: runtime("idle") }));

    await waitFor(() => {
      expect(screen.getByTestId("stop-outcome")).toHaveAttribute("data-outcome", "stopped");
    });
    expect(screen.getByTestId("stop-outcome").textContent).toContain("별개");
  });
});

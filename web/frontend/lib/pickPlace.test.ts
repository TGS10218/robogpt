import { afterEach, describe, expect, it, vi } from "vitest";
import { waitFor } from "@testing-library/react";

import { ApiError } from "./api";
import {
  PICK_AND_PLACE_PATH,
  describePickPlaceReject,
  detectionStartRequest,
  httpPickAndPlace,
} from "./pickPlace";
import { installFetchHarness } from "../test/fetchHarness";

function apiError(status: number, code: string, message = code): ApiError {
  return new ApiError(status, { ok: false, code, message }, PICK_AND_PLACE_PATH);
}

describe("detectionStartRequest", () => {
  it("detection_id 만 넣는다 — label·좌표·chosen_by 자리가 없다", () => {
    expect(detectionStartRequest("1788343985.306379883:0")).toEqual({
      detection_id: "1788343985.306379883:0",
    });
    expect(detectionStartRequest("det-1")).not.toHaveProperty("label");
    expect(detectionStartRequest("det-1")).not.toHaveProperty("chosen_by");
    expect(detectionStartRequest("det-1", "fly_in")).toEqual({
      detection_id: "det-1",
      motion_profile: "fly_in",
    });
    expect(detectionStartRequest("det-1", "safe")).not.toHaveProperty("motion_profile");
  });
});

describe("describePickPlaceReject", () => {
  it("같은 409 에서 expired 와 busy 를 가른다", () => {
    const expired = describePickPlaceReject(apiError(409, "detection_expired"));
    const busy = describePickPlaceReject(apiError(409, "pnp_busy", "runtime is not idle"));

    expect(expired.code).toBe("detection_expired");
    expect(busy.code).toBe("pnp_busy");
    expect(expired.text).toContain("지금 상자 다시 클릭");
    expect(busy.text).toContain("정지 후 idle");
    expect(expired.text).not.toBe(busy.text);
    expect(expired.text).not.toContain("정지 후 idle");
    expect(busy.text).not.toContain("지금 상자 다시 클릭");
    expect(busy.serverMessage).toBe("runtime is not idle");
  });

  it("404 와 503 을 한 문장으로 묶지 않는다", () => {
    const unknown = describePickPlaceReject(apiError(404, "detection_unknown"));
    const unwired = describePickPlaceReject(apiError(503, "pnp_unwired"));

    expect(unknown.code).toBe("detection_unknown");
    expect(unwired.code).toBe("pnp_unwired");
    expect(unknown.text).not.toContain("503");
    expect(unwired.text).not.toContain("404");
    expect(unknown.text).not.toBe(unwired.text);
    expect(unwired.text).toContain("배포/오버레이");
    expect(unknown.serverMessage).toBe("detection_unknown");
    expect(unwired.serverMessage).toBe("pnp_unwired");
  });

  it("code 가 없어도 404 와 503 을 한 문장에 넣지 않는다", () => {
    const notFound = describePickPlaceReject(
      new ApiError(404, { ok: false }, PICK_AND_PLACE_PATH),
    );
    const down = describePickPlaceReject(
      new ApiError(503, { ok: false }, PICK_AND_PLACE_PATH),
    );

    expect(notFound.text).toContain("404");
    expect(notFound.text).not.toContain("503");
    expect(down.text).toContain("503");
    expect(down.text).not.toContain("404");
    expect(notFound.text).not.toBe(down.text);
  });
});

describe("httpPickAndPlace", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("본문은 detection_id 만 보내고 202 를 집힘으로 읽지 않는다", async () => {
    const harness = installFetchHarness();
    const pending = httpPickAndPlace.start(detectionStartRequest("det-1"), "op-token");
    await waitFor(() => expect(harness.calls[0]?.url).toBe(PICK_AND_PLACE_PATH));
    expect(JSON.parse(String(harness.calls[0]?.init?.body))).toEqual({ detection_id: "det-1" });
    harness.respond(PICK_AND_PLACE_PATH, 202, { task_id: "pick_and_place:abc" });

    const accepted = await pending;
    expect(accepted).toEqual({ task_id: "pick_and_place:abc" });
    expect(accepted).not.toHaveProperty("success");
    expect(accepted).not.toHaveProperty("grip_detected");
  });

  it("fly_in 을 고르면 motion_profile 만 더 보낸다", async () => {
    const harness = installFetchHarness();
    const pending = httpPickAndPlace.start(
      detectionStartRequest("det-1", "fly_in"),
      "op-token",
    );
    await waitFor(() => expect(harness.calls[0]?.url).toBe(PICK_AND_PLACE_PATH));
    expect(JSON.parse(String(harness.calls[0]?.init?.body))).toEqual({
      detection_id: "det-1",
      motion_profile: "fly_in",
    });
    harness.respond(PICK_AND_PLACE_PATH, 202, { task_id: "pick_and_place:abc" });
    await pending;
  });

  it("expired 와 busy 응답의 code 를 유지한다", async () => {
    const harness = installFetchHarness();
    const expiredPending = httpPickAndPlace.start(detectionStartRequest("old:0"), "op");
    await waitFor(() => expect(harness.calls).toHaveLength(1));
    harness.respond(PICK_AND_PLACE_PATH, 409, {
      ok: false,
      code: "detection_expired",
      message: "detection expired",
    });
    const expired = await expiredPending.catch((caught: unknown) => caught);
    expect(expired).toBeInstanceOf(ApiError);
    expect((expired as ApiError).code).toBe("detection_expired");
    expect((expired as ApiError).status).toBe(409);

    const busyPending = httpPickAndPlace.start(detectionStartRequest("det-1"), "op");
    await waitFor(() => expect(harness.calls).toHaveLength(2));
    harness.respond(PICK_AND_PLACE_PATH, 409, {
      ok: false,
      code: "pnp_busy",
      message: "runtime is not idle",
    });
    const busy = await busyPending.catch((caught: unknown) => caught);
    expect(busy).toBeInstanceOf(ApiError);
    expect((busy as ApiError).code).toBe("pnp_busy");
    expect((busy as ApiError).status).toBe(409);
    expect(describePickPlaceReject(expired).text).not.toBe(describePickPlaceReject(busy).text);
  });

  it("404 와 503 을 한 Error 문장으로 합치지 않는다", async () => {
    const harness = installFetchHarness();
    const notFound = httpPickAndPlace.start(detectionStartRequest("missing"), "op");
    await waitFor(() => expect(harness.calls).toHaveLength(1));
    harness.respond(PICK_AND_PLACE_PATH, 404, {
      ok: false,
      code: "detection_unknown",
      message: "unknown",
    });
    const unknown = await notFound.catch((caught: unknown) => caught);

    const down = httpPickAndPlace.start(detectionStartRequest("det-1"), "op");
    await waitFor(() => expect(harness.calls).toHaveLength(2));
    harness.respond(PICK_AND_PLACE_PATH, 503, {
      ok: false,
      code: "pnp_unwired",
      message: "not wired",
    });
    const unwired = await down.catch((caught: unknown) => caught);

    expect((unknown as ApiError).status).toBe(404);
    expect((unwired as ApiError).status).toBe(503);
    expect((unknown as ApiError).message).not.toBe((unwired as ApiError).message);
    expect((unknown as ApiError).message).not.toMatch(/404.*503|503.*404/);
  });
});

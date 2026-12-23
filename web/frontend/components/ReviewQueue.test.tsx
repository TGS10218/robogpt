import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ReviewQueue } from "./ReviewQueue";
import { installFetchHarness } from "../test/fetchHarness";
import type { ReviewQueueItem } from "../types/control";

function item(overrides: Partial<ReviewQueueItem> & Pick<ReviewQueueItem, "item_id" | "status">): ReviewQueueItem {
  return {
    command: { command_id: `cmd-${overrides.item_id}`, kind: "home" },
    source: "pipeline",
    summary: overrides.summary ?? overrides.item_id,
    reasons: [],
    created_at: "2026-09-02T00:00:00Z",
    updated_at: "2026-09-02T00:00:00Z",
    last_error: null,
    execution_message: null,
    ...overrides,
  };
}

const items: ReviewQueueItem[] = [
  item({ item_id: "pending-1", status: "needs_review", summary: "대기 항목" }),
  item({
    item_id: "reconfirm-1",
    status: "needs_reconfirm",
    summary: "재시작 강등",
    last_error: "accepted before a restart",
  }),
];

describe("ReviewQueue badges and reconfirm", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders needs_review and needs_reconfirm badges from {items}", async () => {
    const harness = installFetchHarness();
    render(<ReviewQueue operatorToken="op" viewToken="view" />);
    await waitFor(() => expect(harness.calls[0]?.url).toBe("/api/review-queue"));
    harness.respond("/api/review-queue", 200, { items });

    expect(await screen.findByTestId("review-badge-pending-1")).toHaveTextContent("needs_review");
    expect(screen.getByTestId("review-badge-reconfirm-1")).toHaveTextContent("needs_reconfirm");
  });

  it("asks for reconfirm then POSTs approve and reads {item}", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<ReviewQueue operatorToken="op" viewToken="view" />);
    await waitFor(() => expect(harness.calls.length).toBe(1));
    harness.respond("/api/review-queue", 200, { items });

    await user.click(await screen.findByTestId("review-item-reconfirm-1"));
    expect(screen.getByTestId("reconfirm-dialog")).toHaveTextContent(
      "시스템 재시작으로 인해 재확인이 필요합니다",
    );

    await user.click(screen.getByRole("button", { name: "재승인" }));
    await waitFor(() => {
      expect(
        harness.calls.some(
          (call) =>
            call.url === "/api/review-queue/reconfirm-1/decision" && call.init?.method === "POST",
        ),
      ).toBe(true);
    });
    harness.respond("/api/review-queue/reconfirm-1/decision", 200, {
      ok: true,
      item: item({ item_id: "reconfirm-1", status: "executed", summary: "재시작 강등" }),
    });
    await waitFor(() => {
      expect(screen.queryByTestId("review-badge-reconfirm-1")).toBeNull();
    });
  });

  it("exposes only home, jog, and stop in the enqueue form", async () => {
    const harness = installFetchHarness();
    render(<ReviewQueue operatorToken="op" viewToken="view" />);
    await waitFor(() => expect(harness.calls[0]?.url).toBe("/api/review-queue"));
    harness.respond("/api/review-queue", 200, { items: [] });

    const options = [...screen.getByTestId("queue-kind").querySelectorAll("option")].map((node) =>
      node.getAttribute("value"),
    );
    expect(options).toEqual(["home", "jog", "stop"]);
    expect(screen.queryByRole("option", { name: "emergency_stop" })).toBeNull();
  });

  it("POSTs command and summary without source and refreshes the list", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    vi.spyOn(crypto, "randomUUID").mockReturnValue("00000000-0000-4000-8000-000000000001");
    render(<ReviewQueue operatorToken="op" viewToken="view" />);
    await waitFor(() => expect(harness.calls.length).toBe(1));
    harness.respond("/api/review-queue", 200, { items: [] });

    await user.type(screen.getByTestId("queue-summary"), "홈으로 복귀");
    await user.click(screen.getByTestId("queue-submit"));
    await waitFor(() => {
      expect(
        harness.calls.some((call) => call.url === "/api/review-queue" && call.init?.method === "POST"),
      ).toBe(true);
    });
    const posted = harness.calls.find(
      (call) => call.url === "/api/review-queue" && call.init?.method === "POST",
    );
    expect(JSON.parse(String(posted?.init?.body))).toEqual({
      command: { command_id: "00000000-0000-4000-8000-000000000001", kind: "home" },
      summary: "홈으로 복귀",
    });
    const headers = posted?.init?.headers;
    expect(headers).toEqual(expect.objectContaining({ "X-Operator-Token": "op" }));

    harness.respond("/api/review-queue", 200, {
      ok: true,
      item: item({ item_id: "new-1", status: "needs_review", summary: "홈으로 복귀" }),
    });
    await waitFor(() => {
      expect(harness.calls.filter((call) => call.url === "/api/review-queue")).toHaveLength(3);
    });
    harness.respond("/api/review-queue", 200, {
      items: [item({ item_id: "new-1", status: "needs_review", summary: "홈으로 복귀" })],
    });
    expect(await screen.findByTestId("review-badge-new-1")).toHaveTextContent("needs_review");
  });

  it("includes jog axis and distance and never sends emergency_stop", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    vi.spyOn(crypto, "randomUUID").mockReturnValue("00000000-0000-4000-8000-000000000002");
    render(<ReviewQueue operatorToken="op" viewToken="view" />);
    await waitFor(() => expect(harness.calls.length).toBe(1));
    harness.respond("/api/review-queue", 200, { items: [] });

    await user.selectOptions(screen.getByTestId("queue-kind"), "jog");
    await user.selectOptions(screen.getByTestId("queue-jog-axis"), "y");
    await user.clear(screen.getByTestId("queue-jog-distance"));
    await user.type(screen.getByTestId("queue-jog-distance"), "2");
    await user.type(screen.getByTestId("queue-summary"), "Y축 이동");
    await user.click(screen.getByTestId("queue-submit"));
    await waitFor(() => {
      expect(
        harness.calls.some((call) => call.url === "/api/review-queue" && call.init?.method === "POST"),
      ).toBe(true);
    });
    const posted = harness.calls.find(
      (call) => call.url === "/api/review-queue" && call.init?.method === "POST",
    );
    expect(JSON.parse(String(posted?.init?.body))).toEqual({
      command: {
        command_id: "00000000-0000-4000-8000-000000000002",
        kind: "jog",
        axis: "y",
        distance: 2,
      },
      summary: "Y축 이동",
    });
  });
});

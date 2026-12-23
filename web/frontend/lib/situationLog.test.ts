import { describe, expect, it } from "vitest";

import { situationTurns, visibleRuntime } from "./situationLog";
import type { RuntimeSnapshot } from "../types/control";

const pnp: RuntimeSnapshot = {
  status: "running",
  task_id: "pick_and_place:one",
  step: 1,
  message: "approach",
  revision: 3,
};

function texts(runtime: RuntimeSnapshot | null = pnp, extra: Partial<Parameters<typeof situationTurns>[0]> = {}) {
  return situationTurns({
    runtime,
    reject: null,
    awaitingAdmission: false,
    detections: [],
    ...extra,
  }).map((turn) => turn.text);
}

describe("situationTurns — 관측 문장", () => {
  it("runtime 없이 접근·내려가기를 만들지 않는다", () => {
    expect(texts(null).join(" ")).not.toMatch(/접근|내려가/);
    expect(texts(null)).toEqual([]);
  });

  it("message 가 approach 이거나 step 이 approach 일 때만 접근 보고", () => {
    expect(texts(pnp)).toContain("접근 보고");
    expect(texts({ ...pnp, step: 1, message: "busy", revision: 4 })).toContain("접근 보고");
    expect(texts({ ...pnp, step: 3, message: "grip", revision: 5 })).not.toContain("접근 보고");
  });

  it("내려가기 보고는 descend message 또는 descend step 일 때만", () => {
    expect(texts({ ...pnp, step: 2, message: "descend", revision: 6 })).toContain("내려가기 보고");
    expect(texts({ ...pnp, step: 3, message: "grip", revision: 7 })).not.toContain("내려가기 보고");
    expect(texts({ ...pnp, step: 2, message: "descend", revision: 6 }).join(" ")).not.toMatch(
      /지금 내려가는 중/,
    );
  });

  it("LLM 식 「잡고 있습니다」를 진행 칸에 넣지 않는다", () => {
    expect(texts({ ...pnp, step: 3, message: "grip", revision: 8 }).join(" ")).not.toMatch(
      /잡고 있습니다/,
    );
    expect(texts({ ...pnp, step: 3, message: "grip", revision: 8 })).toContain("잡기 보고");
  });

  it("revision 이 같으면 같은 진행 문장 하나다", () => {
    const first = situationTurns({
      runtime: pnp, reject: null, awaitingAdmission: false, detections: [],
    });
    const second = situationTurns({
      runtime: pnp, reject: null, awaitingAdmission: false, detections: [],
    });
    expect(first.filter((turn) => turn.kind === "progress")).toHaveLength(1);
    expect(second).toEqual(first);
  });

  it("202 접수와 들어 올리기 보고를 같은 급으로 두지 않는다", () => {
    const admitted = situationTurns({
      runtime: null, reject: null, awaitingAdmission: true, detections: [],
    });
    const lifted = situationTurns({
      runtime: { ...pnp, step: 4, message: "lift", revision: 9 },
      reject: null,
      awaitingAdmission: false,
      detections: [],
    });
    expect(admitted[0]?.kind).toBe("admission");
    expect(admitted[0]?.weight).toBe("low");
    expect(admitted[0]?.text).not.toMatch(/잡았습니다/);
    expect(lifted[0]?.kind).toBe("progress");
    expect(lifted[0]?.weight).toBe("high");
    expect(lifted[0]?.text).toBe("들어 올리기 보고");
  });

  it("failed·stopping·needs_review 를 진행 중으로 그리지 않는다", () => {
    expect(texts({ ...pnp, status: "failed", message: "grip failed", revision: 10 })).toEqual([
      "작업 실패 보고 — grip failed",
    ]);
    expect(texts({ ...pnp, status: "stopping", message: "approach", revision: 11 })).toEqual([
      "중지 처리 중",
    ]);
    expect(texts({ ...pnp, message: "needs_review:budget", revision: 12 })[0]).toBe(
      "운영자 확인 대기 — 아래 승인 큐를 보십시오.",
    );
  });

  it("pick_and_place 가 아닌 task_id 는 진행 문장을 만들지 않는다", () => {
    expect(texts({ ...pnp, task_id: "other:one" })).toEqual([]);
  });

  it("transfer 를 지금 하는 일로 쓰지 않는다", () => {
    expect(texts({ ...pnp, step: 5, message: "transfer", revision: 13 })).toEqual([
      "1단계(집기) 이후의 보고입니다",
    ]);
  });

  it("같은 label 이 둘이면 되묻고, 프론트가 클래스 이름을 짓지 않는다", () => {
    const turns = situationTurns({
      runtime: null,
      reject: null,
      awaitingAdmission: false,
      detections: [
        { detection_id: "a", label: "hammer" },
        { detection_id: "b", label: "hammer" },
      ],
    });
    expect(turns).toEqual([
      {
        id: "clarify:hammer",
        kind: "clarify",
        text: "hammer 2개입니다. 상자를 클릭해 주세요.",
        weight: "high",
      },
    ]);
  });
});

describe("visibleRuntime", () => {
  it("접수한 task_id 와 다를 때 진행 관측을 숨긴다", () => {
    expect(visibleRuntime(pnp, "pick_and_place:other")).toBeNull();
    expect(visibleRuntime(pnp, "pick_and_place:one")).toBe(pnp);
    expect(visibleRuntime(pnp, null)).toBeNull();
  });
});

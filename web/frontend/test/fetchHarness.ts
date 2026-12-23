import { vi } from "vitest";

export interface HarnessResponse {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
}

export interface FetchCall {
  url: string;
  init: RequestInit | undefined;
}

export function installFetchHarness() {
  const pending = new Map<string, Array<(value: HarnessResponse) => void>>();
  const calls: FetchCall[] = [];

  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    return new Promise<HarnessResponse>((resolve) => {
      const queue = pending.get(url) ?? [];
      queue.push(resolve);
      pending.set(url, queue);
    });
  });

  vi.stubGlobal("fetch", fetchMock);

  function respond(url: string, status: number, body: unknown): void {
    const queue = pending.get(url) ?? [];
    const next = queue.shift();
    if (next === undefined) {
      throw new Error(`no pending fetch for ${url}`);
    }
    pending.set(url, queue);
    next({
      ok: status >= 200 && status < 300,
      status,
      json: async () => body,
    });
  }

  function commandPosts(): FetchCall[] {
    return calls.filter((call) => call.url === "/api/robot/commands" && call.init?.method === "POST");
  }

  return { fetchMock, calls, respond, commandPosts };
}

export const CONNECTED_SNAPSHOT = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 1,
  detail: "",
};

export const TEACHING_SNAPSHOT = {
  ...CONNECTED_SNAPSHOT,
  robot_state: 4,
};

export const IDLE_RUNTIME = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 0,
};

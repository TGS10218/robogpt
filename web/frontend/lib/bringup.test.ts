import { describe, expect, it } from "vitest";

import {
  BRINGUP_PATH,
  bringupToggleBody,
  canStartBringup,
  canStopBringup,
  formatContainerRunning,
} from "./bringup";
import { API } from "@shared/types";
import type { BringupStatus } from "@shared/types";

const host: BringupStatus = {
  running: true,
  managed: false,
  container_running: null,
  detail: "host bringup is answering",
};

const composeDown: BringupStatus = {
  running: false,
  managed: true,
  container_running: false,
  detail: "compose robot-driver is stopped",
};

const composeUp: BringupStatus = {
  running: true,
  managed: true,
  container_running: true,
  detail: "compose robot-driver is running",
};

describe("bringup wire helpers", () => {
  it("uses the shared path and does not add extra POST keys", () => {
    expect(BRINGUP_PATH).toBe(API.bringup);
    expect(bringupToggleBody("on")).toEqual({ action: "on" });
    expect(Object.keys(bringupToggleBody("off"))).toEqual(["action"]);
  });

  it("host stack cannot be toggled; compose stopped can start; compose running can stop", () => {
    expect(canStartBringup(host)).toBe(false);
    expect(canStopBringup(host)).toBe(false);
    expect(canStartBringup(composeDown)).toBe(true);
    expect(canStopBringup(composeDown)).toBe(false);
    expect(canStartBringup(composeUp)).toBe(false);
    expect(canStopBringup(composeUp)).toBe(true);
    expect(formatContainerRunning(null)).toBe("없음");
  });
});

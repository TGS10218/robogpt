import { API, type BringupAction, type BringupStatus } from "@shared/types";

export const BRINGUP_PATH = API.bringup;

export type BringupProbe =
  | { status: "unread" }
  | { status: "error"; detail: string }
  | { status: "ok"; snapshot: BringupStatus };

export function canStartBringup(snapshot: BringupStatus): boolean {
  return snapshot.managed && !snapshot.running && snapshot.container_running !== true;
}

export function canStopBringup(snapshot: BringupStatus): boolean {
  return snapshot.managed && snapshot.container_running === true;
}

export function formatContainerRunning(value: boolean | null): string {
  if (value === true) return "실행";
  if (value === false) return "정지";
  return "없음";
}

export function formatManaged(managed: boolean): string {
  return managed ? "compose robot-driver" : "호스트 (웹 불가)";
}

export function formatLinkRunning(running: boolean): string {
  return running ? "연결됨" : "끊김";
}

export function bringupToggleBody(action: BringupAction): { action: BringupAction } {
  return { action };
}

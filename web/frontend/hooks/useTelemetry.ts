import { useEffect, useRef, useState } from "react";

import { TELEMETRY_CLOSE_POLICY_VIOLATION } from "@shared/bridge-types";

import {
  TELEMETRY_AUTH_ERROR,
  authFrame,
  overlaySocketLostRobot,
  parseTelemetryPayload,
  reconnectDelayMs,
  shouldApplyRevision,
  telemetrySocketUrl,
  type TelemetryConnectionState,
  type TelemetryPayload,
} from "../lib/telemetry";
import { readStoredTokens } from "../lib/tokens";

export type WebSocketFactory = new (url: string, protocols?: string | string[]) => WebSocket;

export interface UseTelemetryOptions {
  enabled?: boolean;
  socketFactory?: WebSocketFactory;
  url?: string;
}

export interface UseTelemetryResult {
  state: TelemetryConnectionState;
  isConnected: boolean;
  lastRevision: number | null;
  telemetry: TelemetryPayload | null;
  lastPacketAt: number | null;
  connectedAt: number | null;
  authRejected: boolean;
}

export function useTelemetry(options: UseTelemetryOptions = {}): UseTelemetryResult {
  const enabled = options.enabled !== false;
  const [state, setState] = useState<TelemetryConnectionState>(
    enabled ? "connecting" : "disconnected",
  );
  const [telemetry, setTelemetry] = useState<TelemetryPayload | null>(null);
  const [lastRevision, setLastRevision] = useState<number | null>(null);
  const [lastPacketAt, setLastPacketAt] = useState<number | null>(null);
  const [connectedAt, setConnectedAt] = useState<number | null>(null);
  const [authRejected, setAuthRejected] = useState(false);
  const lastRevisionRef = useRef<number | null>(null);
  const failedAttemptsRef = useRef(0);
  const socketRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!enabled) {
      setState("disconnected");
      setConnectedAt(null);
      return;
    }

    let stopped = false;
    const Factory = options.socketFactory ?? WebSocket;
    const url = options.url ?? telemetrySocketUrl();

    function clearTimer(): void {
      if (timerRef.current !== null) {
        clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    }

    function closeSocket(): void {
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket !== null) {
        socket.onopen = null;
        socket.onclose = null;
        socket.onerror = null;
        socket.onmessage = null;
        if (socket.readyState === 0 || socket.readyState === 1) {
          socket.close();
        }
      }
    }

    function connect(): void {
      if (stopped) {
        return;
      }
      closeSocket();
      setAuthRejected(false);
      setState("connecting");
      // Browsers cannot set X-View-Token on WebSocket and a Sec-WebSocket-Protocol
      // the server does not select would fail the handshake, so the token goes in
      // the first frame after open (#92). Query-string tickets are forbidden.
      // Connect same-origin only. Reconnect never replays a robot command.
      const socket = new Factory(url);
      socketRef.current = socket;

      socket.onopen = () => {
        if (stopped || socketRef.current !== socket) {
          return;
        }
        socket.send(authFrame(readStoredTokens()));
        failedAttemptsRef.current = 0;
        setConnectedAt(Date.now());
        setState("connected");
      };

      socket.onerror = () => {
        if (stopped || socketRef.current !== socket) {
          return;
        }
        setConnectedAt(null);
        setTelemetry((current) => overlaySocketLostRobot(current));
        setState("error");
      };

      socket.onmessage = (event: MessageEvent<string>) => {
        if (stopped || socketRef.current !== socket) {
          return;
        }
        let parsed: unknown;
        try {
          parsed = JSON.parse(event.data) as unknown;
        } catch {
          return;
        }
        const payload = parseTelemetryPayload(parsed);
        if (payload === null) {
          return;
        }
        setLastPacketAt(Date.now());
        if (!shouldApplyRevision(lastRevisionRef.current, payload.revision)) {
          return;
        }
        lastRevisionRef.current = payload.revision;
        setLastRevision(payload.revision);
        setLastPacketAt(Date.now());
        setTelemetry(payload);
      };

      socket.onclose = (event: CloseEvent) => {
        if (stopped || socketRef.current !== socket) {
          return;
        }
        socketRef.current = null;
        setConnectedAt(null);
        setTelemetry((current) => overlaySocketLostRobot(current));
        if (event.code === TELEMETRY_CLOSE_POLICY_VIOLATION) {
          setAuthRejected(true);
          setState("error");
          console.error(TELEMETRY_AUTH_ERROR, event.code);
          return;
        }
        setState("disconnected");
        const delay = reconnectDelayMs(failedAttemptsRef.current);
        failedAttemptsRef.current += 1;
        clearTimer();
        timerRef.current = setTimeout(() => {
          timerRef.current = null;
          connect();
        }, delay);
      };
    }

    connect();

    return () => {
      stopped = true;
      clearTimer();
      closeSocket();
    };
  }, [enabled, options.socketFactory, options.url]);

  return {
    state,
    isConnected: state === "connected",
    lastRevision,
    telemetry,
    lastPacketAt,
    connectedAt,
    authRejected,
  };
}

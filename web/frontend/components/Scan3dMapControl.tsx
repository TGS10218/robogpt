import { useRef, useState } from "react";

import { API } from "@shared/types";
import { geometryLabelCount, type GeometryLabelCount } from "../lib/geometryDetection";
import { describeScan3dMapReject, startScan3dMap } from "../lib/scan3dMap";
import type { TelemetryDetections } from "../lib/telemetry";

interface Scan3dMapControlProps {
  detections?: TelemetryDetections | null;
  operatorToken?: string;
}

function geometryCopy(count: GeometryLabelCount): string {
  if (count.status === "unknown") {
    return "기하 검출 미관측 — 상자 여부를 모릅니다.";
  }
  if (count.count === 0) {
    return "기하 라벨(geometry:) 0건";
  }
  return `기하 라벨 ${count.count}건 — 위 영상에서 파란 상자`;
}

/**
 * 실습 화면의 3D 맵핑 트리거.
 *
 * 클릭은 `API.scan3dMap` 에 빈 본문만 보낸다. 로봇이 순회 중인 것처럼
 * 스피너를 켜지 않는다 — 진행은 런타임 칸이다. 기하 상자는 WS detections 의
 * `label` 접두사로만 센다. 잡기는 기존 `pick_and_place` 클릭 경로다.
 */
export function Scan3dMapControl({
  detections = null,
  operatorToken = "",
}: Scan3dMapControlProps) {
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const inFlight = useRef(false);
  const count = geometryLabelCount(detections);

  async function start(): Promise<void> {
    if (inFlight.current) return;
    inFlight.current = true;
    setSending(true);
    setError(null);
    try {
      await startScan3dMap(operatorToken);
    } catch (caught: unknown) {
      setError(describeScan3dMapReject(caught).text);
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }

  return (
    <section className="scan-3d-map" data-testid="scan-3d-map" aria-labelledby="scan-3d-map-heading">
      <div className="scan-3d-map-row">
        <h2 id="scan-3d-map-heading" className="scan-3d-map-heading">
          3D 맵핑
        </h2>
        <button
          type="button"
          className="scan-3d-map-button"
          data-testid="scan-3d-map-start"
          disabled={sending}
          aria-describedby={error ? "scan-3d-map-error" : "scan-3d-map-hint"}
          onClick={() => {
            void start();
          }}
        >
          3D 맵핑 스캔
        </button>
      </div>
      <p className="muted" id="scan-3d-map-hint">
        {API.scan3dMap} 빈 본문으로 스캔을 시작합니다. 진행은 런타임 칸입니다.
      </p>
      {error ? (
        <p className="banner banner-warn" role="status" id="scan-3d-map-error" data-testid="scan-3d-map-error">
          {error}
        </p>
      ) : null}
      <p className="muted" data-testid="scan-3d-map-geometry-count" data-status={count.status}>
        {geometryCopy(count)}
      </p>
    </section>
  );
}

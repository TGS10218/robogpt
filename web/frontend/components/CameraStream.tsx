import { useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from "react";

import {
  detectionToOverlayPercent,
  letterboxContentBox,
  STREAM_FRAME_HEIGHT,
  STREAM_FRAME_WIDTH,
} from "../lib/bboxOverlay";
import { streamPath } from "../lib/stream";
import { isGeometryLabel } from "../lib/geometryDetection";
import {
  detectionOverlayStatus,
  type TelemetryConnectionState,
  type TelemetryDetection,
  type TelemetryDetections,
} from "../lib/telemetry";

interface CameraStreamProps {
  ready: boolean;
  generation: number;
  onRetry: () => void;
  /** WS telemetry detections. null = 미관측, [] = 모델이 0건. 보낸 명령이 아니다. */
  detections?: TelemetryDetections | null;
  /** 관측 소켓. 끊겨도 MJPEG 는 살 수 있다 — 상자가 없다고 영상을 탓하지 않는다. */
  wsState?: TelemetryConnectionState;
  /** 지금 선택된 detection_id. 선택 UI 를 쓰지 않으면 생략한다. */
  selectedDetectionId?: string | null;
  /**
   * 잡기 실행 대상. 클릭 선택과 다르다. 현재 프레임에 그 id 가 있을 때만
   * 상자를 강조한다 — 없으면 그리지 않고, occupancy 를 짐작하지 않는다.
   */
  emphasisDetectionId?: string | null;
  /** 상자를 고르면 호출된다. 주지 않으면 상자는 클릭할 수 없는 그림으로 남는다. */
  onSelectDetection?: (detection: TelemetryDetection) => void;
  /** 라이브 프레임을 얼릴 때 쓴다. 선택. */
  frameRef?: MutableRefObject<HTMLImageElement | null>;
}

export function CameraStream({
  ready,
  generation,
  onRetry,
  detections,
  wsState,
  selectedDetectionId,
  emphasisDetectionId,
  onSelectDetection,
  frameRef: frameRefProp,
}: CameraStreamProps) {
  const [broken, setBroken] = useState(false);
  const frameRef = useRef<HTMLImageElement | null>(null);
  const [boxSize, setBoxSize] = useState({ width: 0, height: 0 });

  function bindFrame(node: HTMLImageElement | null): void {
    frameRef.current = node;
    if (frameRefProp == null) {
      return;
    }
    frameRefProp.current = node;
  }

  useEffect(() => {
    setBroken(false);
  }, [generation]);

  function measure(): void {
    const frame = frameRef.current;
    if (frame === null) {
      return;
    }
    const rect = frame.getBoundingClientRect();
    setBoxSize({ width: rect.width, height: rect.height });
  }

  useLayoutEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [ready, generation, broken]);

  const naturalWidth = frameRef.current?.naturalWidth ?? 0;
  const naturalHeight = frameRef.current?.naturalHeight ?? 0;
  const imageWidth = naturalWidth > 0 ? naturalWidth : STREAM_FRAME_WIDTH;
  const imageHeight = naturalHeight > 0 ? naturalHeight : STREAM_FRAME_HEIGHT;
  const content = letterboxContentBox(boxSize.width, boxSize.height, imageWidth, imageHeight);
  const boxes = detections == null ? [] : detections.detections;

  return (
    <section className="camera-stream" aria-labelledby="camera-stream-heading">
      <div className="panel-header">
        <h3 id="camera-stream-heading">카메라</h3>
        <button type="button" onClick={onRetry}>
          세션 재발급
        </button>
      </div>
      <p className="muted">
        물체와 주변 공간이 잘 보이는지 확인하세요.
      </p>
      <p className="muted" data-testid="camera-detections-status">
        {detectionOverlayStatus(detections, wsState)}
      </p>
      {!ready ? (
        <p className="empty" data-testid="camera-stream-empty">
          스트림 세션이 없습니다. 운영자 토큰으로 쿠키를 발급하세요.
        </p>
      ) : broken ? (
        <p className="banner banner-error" role="alert" data-testid="camera-stream-error">
          스트림을 열 수 없습니다. 쿠키가 없거나 만료됐을 수 있습니다.
        </p>
      ) : (
        <div className="camera-stream-stage">
          <img
            ref={bindFrame}
            key={generation}
            className="camera-stream-frame"
            data-testid="camera-stream"
            src={streamPath()}
            alt="카메라 컬러 스트림"
            onLoad={measure}
            onError={() => setBroken(true)}
          />
          <div className="camera-stream-overlay" data-testid="camera-bbox-overlay">
            {boxes.map((item) => {
              const box = detectionToOverlayPercent(item, content, boxSize.width, boxSize.height);
              const selected = selectedDetectionId === item.detection_id;
              const emphasis = emphasisDetectionId === item.detection_id;
              const geometry = isGeometryLabel(item.label);
              const style = {
                left: `${box.left}%`,
                top: `${box.top}%`,
                width: `${box.width}%`,
                height: `${box.height}%`,
              };
              const common = {
                className: "camera-bbox",
                "data-testid": "camera-bbox",
                "data-detection-id": item.detection_id,
                "data-has-position": item.has_position ? "true" : "false",
                "data-selected": selected ? "true" : "false",
                "data-emphasis": emphasis ? "true" : "false",
                "data-geometry": geometry ? "true" : "false",
                style,
              };
              // 선택 콜백이 없으면 그림으로 둡니다 — 누를 수 없는 것을 누를 수 있게
              // 보이지 않도록, 버튼으로 만들지 않습니다.
              if (onSelectDetection === undefined) {
                return (
                  <div key={item.detection_id} {...common}>
                    <span className="camera-bbox-label">{item.label}</span>
                  </div>
                );
              }
              return (
                <button
                  key={item.detection_id}
                  type="button"
                  {...common}
                  // 상자는 토글이 아니라 선택입니다. aria-pressed 로 선택 상태를
                  // 색 말고도 알립니다.
                  aria-pressed={selected}
                  aria-label={`${item.label} 선택`}
                  onClick={() => onSelectDetection(item)}
                >
                  <span className="camera-bbox-label">{item.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}

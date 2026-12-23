import { useEffect, useId, useState } from "react";

import type { StreamOverlayBox } from "../../lib/streamFrame";

interface SnapshotCardProps {
  imageSrc: string;
  box?: StreamOverlayBox | null;
}

function overlayStyles(box: StreamOverlayBox): {
  bbox: { left: string; top: string; width: string; height: string };
  cross: { left: string; top: string };
} {
  return {
    bbox: {
      left: `${box.x * 100}%`,
      top: `${box.y * 100}%`,
      width: `${box.width * 100}%`,
      height: `${box.height * 100}%`,
    },
    cross: {
      left: `${(box.x + box.width / 2) * 100}%`,
      top: `${(box.y + box.height / 2) * 100}%`,
    },
  };
}

/**
 * 대화 안에 얼린 카메라 한 장. 정규화 박스가 있으면 BBox와 가운데 십자선을 그린다.
 * `target_uv` HTTP 필드를 발명하지 않는다 — TelemetryDetection x/y/width/height.
 */
export function SnapshotCard({ imageSrc, box = null }: SnapshotCardProps) {
  const [open, setOpen] = useState(false);
  const titleId = useId();
  const overlay = box == null ? null : overlayStyles(box);

  useEffect(() => {
    if (!open) {
      return;
    }
    function onKey(event: KeyboardEvent): void {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <button
        type="button"
        className="gpt-snapshot-thumb"
        data-testid="gpt-snapshot"
        aria-label="파지 기준 스냅샷 확대"
        onClick={() => setOpen(true)}
      >
        <span className="gpt-snapshot-frame">
          <img src={imageSrc} alt="파지 기준 스냅샷" />
          {overlay !== null ? (
            <>
              <span className="gpt-snapshot-bbox" data-testid="gpt-snapshot-bbox" style={overlay.bbox} />
              <span
                className="gpt-snapshot-crosshair"
                data-testid="gpt-snapshot-crosshair"
                style={overlay.cross}
              />
            </>
          ) : null}
        </span>
      </button>
      {open ? (
        <div
          className="gpt-snapshot-modal"
          data-testid="gpt-snapshot-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
        >
          <p id={titleId} className="visually-hidden">
            파지 기준 스냅샷
          </p>
          <button
            type="button"
            className="gpt-snapshot-modal-backdrop"
            aria-label="닫기"
            data-testid="gpt-snapshot-close"
            onClick={() => setOpen(false)}
          />
          <div className="gpt-snapshot-modal-body">
            <span className="gpt-snapshot-frame gpt-snapshot-frame-large">
              <img src={imageSrc} alt="파지 기준 스냅샷 확대" />
              {overlay !== null ? (
                <>
                  <span className="gpt-snapshot-bbox" style={overlay.bbox} />
                  <span className="gpt-snapshot-crosshair" style={overlay.cross} />
                </>
              ) : null}
            </span>
          </div>
        </div>
      ) : null}
    </>
  );
}

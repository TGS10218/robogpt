"""Latest-frame buffer and MJPEG framing — the two places back-pressure hides.

Two rules from docs/architecture/web-ros.md §9-2, both mechanical:

drop-oldest
    A slow client must not grow a queue. `LatestFrame` keeps exactly one frame
    and overwrites it, so a viewer that falls behind skips frames instead of
    delaying the ones behind it. There is no list to grow.

encode once
    The relay carries `sensor_msgs/CompressedImage`, which is already JPEG, so
    the gateway re-encodes nothing and fans the same bytes out to every viewer.
    A frame whose `format` is not JPEG is dropped, not served: passing an
    unknown payload through as `image/jpeg` shows the viewer a broken image and
    hides the real fault (a camera profile change) behind it.
"""

import threading
from dataclasses import dataclass

BOUNDARY = "rokeyframe"
CONTENT_TYPE = f"multipart/x-mixed-replace; boundary={BOUNDARY}"
# CompressedImage.format is free text ("jpeg", "rgb8; jpeg compressed bgr8", ...).
# Match on the substring both realsense and image_transport agree on.
JPEG_MARKERS = ("jpeg", "jpg")


class UnsupportedFrameFormat(ValueError):
    """The topic carries something other than JPEG. Drop it; do not relabel it."""


@dataclass(frozen=True, slots=True)
class Frame:
    data: bytes
    sequence: int


def is_jpeg(format_text: str) -> bool:
    lowered = format_text.lower()
    return any(marker in lowered for marker in JPEG_MARKERS)


class LatestFrame:
    """One slot, overwritten in place. Readers wait for the next sequence number."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._frame: Frame | None = None
        self._sequence = 0

    def publish(self, data: bytes, format_text: str) -> None:
        if not is_jpeg(format_text):
            raise UnsupportedFrameFormat(
                f"expected a JPEG CompressedImage, got format {format_text!r}"
            )
        with self._condition:
            self._sequence += 1
            self._frame = Frame(data=data, sequence=self._sequence)
            self._condition.notify_all()

    def latest(self) -> Frame | None:
        with self._condition:
            return self._frame

    def wait_for_next(self, after: int, timeout: float) -> Frame | None:
        """Block until a frame newer than `after` arrives, or the timeout expires.

        Returns None on timeout so the caller can end the response instead of
        holding a socket open against a camera that stopped publishing.
        """
        deadline_condition = self._condition
        with deadline_condition:
            if self._frame is not None and self._frame.sequence > after:
                return self._frame
            deadline_condition.wait(timeout)
            if self._frame is not None and self._frame.sequence > after:
                return self._frame
            return None


def mjpeg_part(data: bytes) -> bytes:
    """One multipart chunk. Content-Length is required — viewers stall without it."""

    header = (
        f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(data)}\r\n\r\n"
    ).encode("ascii")
    return header + data + b"\r\n"

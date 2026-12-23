import threading

import pytest
from rokey_p2_stream.frames import (
    BOUNDARY,
    LatestFrame,
    UnsupportedFrameFormat,
    is_jpeg,
    mjpeg_part,
)


def test_publish_overwrites_instead_of_queueing() -> None:
    # drop-oldest (§9-2): a slow viewer skips frames, it does not build a queue
    # that delays the frames behind it.
    buffer = LatestFrame()
    for index in range(5):
        buffer.publish(f"frame-{index}".encode(), "jpeg")

    latest = buffer.latest()

    assert latest is not None
    assert latest.data == b"frame-4"
    assert latest.sequence == 5


def test_reader_waiting_on_an_old_sequence_gets_the_newest_frame() -> None:
    buffer = LatestFrame()
    buffer.publish(b"first", "jpeg")
    buffer.publish(b"second", "jpeg")

    frame = buffer.wait_for_next(after=1, timeout=0.1)

    assert frame is not None
    assert frame.data == b"second"


def test_wait_returns_none_when_the_camera_stops() -> None:
    # A held socket against a dead camera looks like a working stream. Time out.
    buffer = LatestFrame()
    buffer.publish(b"only", "jpeg")

    assert buffer.wait_for_next(after=1, timeout=0.05) is None


def test_wait_wakes_up_on_the_next_publish() -> None:
    buffer = LatestFrame()
    seen: list[bytes] = []

    def reader() -> None:
        frame = buffer.wait_for_next(after=0, timeout=2.0)
        if frame is not None:
            seen.append(frame.data)

    thread = threading.Thread(target=reader)
    thread.start()
    buffer.publish(b"late", "jpeg")
    thread.join(timeout=2.0)

    assert seen == [b"late"]


@pytest.mark.parametrize(
    "format_text",
    ["jpeg", "JPEG", "rgb8; jpeg compressed bgr8", "bgr8; jpg compressed"],
)
def test_jpeg_formats_are_accepted(format_text: str) -> None:
    assert is_jpeg(format_text)
    LatestFrame().publish(b"data", format_text)


@pytest.mark.parametrize("format_text", ["png", "16UC1; png compressed", "", "rgb8"])
def test_non_jpeg_payloads_are_dropped_not_relabelled(format_text: str) -> None:
    # Serving a PNG as image/jpeg shows a broken image and hides the real cause
    # (a changed camera profile) behind it.
    buffer = LatestFrame()

    with pytest.raises(UnsupportedFrameFormat):
        buffer.publish(b"data", format_text)

    assert buffer.latest() is None


def test_mjpeg_part_carries_a_content_length() -> None:
    # Viewers stall on a part without Content-Length.
    part = mjpeg_part(b"abcd")

    assert part.startswith(f"--{BOUNDARY}\r\n".encode())
    assert b"Content-Type: image/jpeg\r\n" in part
    assert b"Content-Length: 4\r\n\r\n" in part
    assert part.endswith(b"abcd\r\n")

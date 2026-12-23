"""ROS-independent gates on one captured utterance.

Whisper-class models do not report a confidence, and they do not stay silent
when the audio is silent — they emit fluent, well-formed text for room tone.
Publishing that would be inventing a command, which is the one thing this repo
never does with a model output (`AGENTS.md` 「실패 처리」: provider 실패·입력
부재를 정상 판정으로 바꾸지 않습니다). So an utterance is gated twice, and both
gates live here where CI can run them without an audio stack or an API key:

1. `rms_dbfs` over the recorded PCM, **before** the request leaves. Silence is
   free to detect locally and expensive to let a provider narrate.
2. `speech_refusal` over the response's `verbose_json` segments, after.

`confidence_from_segments` turns `avg_logprob` — the mean natural-log token
probability the provider reports per segment — into a 0..1 number by
exponentiating the duration-weighted mean. That is a **derived** quantity, not
a probability the provider stated; `VoiceTranscript.msg` repeats the warning so
a reader downstream cannot mistake it for one.

Response accessors go through `field` because the provider SDK returns objects
in some versions and plain dicts in others, and a silent `AttributeError` here
would look like "no segments" — which is a refusal reason, so the failure would
present as an unusually quiet room rather than as a broken parse.
"""

from __future__ import annotations

import math
import sys
from array import array
from collections.abc import Mapping, Sequence
from typing import Any

FULL_SCALE = 32768.0


def field(item: Any, name: str) -> Any:
    """One field off a provider response, whether it came back as an object or a dict."""

    if isinstance(item, Mapping):
        return item.get(name)
    return getattr(item, name, None)


def _number(segment: Any, name: str) -> float | None:
    value = field(segment, name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def rms_dbfs(pcm: bytes) -> float:
    """Level of 16-bit little-endian mono PCM, in dBFS. Digital silence is -inf.

    -inf rather than a sentinel number: it compares correctly against any
    threshold, and there is no floor value that could be mistaken for a
    measurement of a very quiet room.
    """

    if len(pcm) % 2:
        raise ValueError(f"PCM length {len(pcm)} is not a whole number of 16-bit samples")
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder == "big":
        # The wire format is little-endian; `array` is native.
        samples.byteswap()
    if not samples:
        raise ValueError("PCM buffer is empty")
    mean_square = sum(float(sample) * float(sample) for sample in samples) / len(samples)
    if mean_square <= 0.0:
        return float("-inf")
    return 20.0 * math.log10(math.sqrt(mean_square) / FULL_SCALE)


def level_refusal(*, level_dbfs: float, min_level_dbfs: float) -> str | None:
    """Why this recording must not be sent to the provider, or None."""

    if level_dbfs < min_level_dbfs:
        return (
            f"recorded level {level_dbfs:.1f} dBFS is below the {min_level_dbfs:.1f} dBFS "
            "speech floor; not transcribing silence"
        )
    return None


def confidence_from_segments(segments: Sequence[Any]) -> float | None:
    """Duration-weighted mean `avg_logprob`, exponentiated into 0..1.

    None when no segment carries a usable `avg_logprob` — the caller must then
    refuse rather than substitute a number. Segments with a non-positive
    duration fall back to equal weighting so a provider that omits `start`/`end`
    still yields a value instead of a division by zero.
    """

    pairs: list[tuple[float, float]] = []
    for segment in segments:
        logprob = _number(segment, "avg_logprob")
        if logprob is None:
            continue
        start = _number(segment, "start")
        end = _number(segment, "end")
        duration = (end - start) if (start is not None and end is not None) else 0.0
        pairs.append((logprob, max(duration, 0.0)))
    if not pairs:
        return None
    total_weight = sum(weight for _, weight in pairs)
    if total_weight > 0.0:
        mean = sum(logprob * weight for logprob, weight in pairs) / total_weight
    else:
        mean = sum(logprob for logprob, _ in pairs) / len(pairs)
    return min(1.0, max(0.0, math.exp(mean)))


def speech_refusal(
    *,
    text: str,
    segments: Sequence[Any],
    max_no_speech_prob: float,
) -> str | None:
    """Why this response must not be published as a transcript, or None.

    An empty transcript is refused rather than published: `VoiceTranscript`
    keeps empty text on purpose and `VoiceIntentPolicy` routes it to review, but
    that is the *pipeline's* handling of a real empty utterance. Here we know
    something more specific — nothing was said — and a reason beats a blank.
    """

    if not segments:
        return "provider returned no segments; there is nothing to attribute the text to"
    if not text.strip():
        return "provider returned empty text"
    probs = [
        value
        for value in (_number(segment, "no_speech_prob") for segment in segments)
        if value is not None
    ]
    if probs and max(probs) >= max_no_speech_prob:
        return (
            f"no_speech_prob {max(probs):.3f} reached the {max_no_speech_prob:.3f} threshold; "
            "the text is more likely narrated silence than speech"
        )
    return None

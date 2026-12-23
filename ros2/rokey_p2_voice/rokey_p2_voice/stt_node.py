"""STT node: one utterance in, one VoiceTranscript out.

Adapted from `docs/reference/DAY1-corecode/VoiceProcessing/` (STT.py,
MicController.py, audio_device.py). What changed from the course code and why
is written down at the bottom of this docstring — the differences are the
review, not decoration.

Boundary. This node owns the microphone and the STT provider SDK and nothing
else. It does not decide what the operator asked for: mapping a transcript to
an action is the intent stage's job (`voice_node`, `ports.speech.IntentExtractor`),
and deciding whether that action may run belongs to `VoiceIntentPolicy` in the
core layer. Splitting the STT stage into its own process is not decomposition
for its own sake — capture blocks for `record_seconds` and the provider round
trip blocks for as long as it takes, and neither may sit in an executor that
also has to answer a safety call.

Trigger. `~/listen` (`std_srvs/Trigger`) records one utterance and answers with
the transcript_id or with the reason there is none. Wake-word detection is
**not implemented**: `wakeup_word.py` needs `openwakeword` and a `.tflite`
asset, and a node holding an open microphone through a live robot demo is a
decision for the team, not a default. The seam is `_capture_and_publish`; a
wake-word loop calls the same method.

Silence over invention (the same rule `detection_node` follows). Three things
stop this node from publishing a command nobody gave:

- Unset `stt_model` / `stt_model_version` / API key: the node starts, serves
  `~/listen`, and refuses every call with the reason. It never opens the
  microphone.
- A recording below `min_level_dbfs`: refused locally, before the request goes
  out. Whisper-class models narrate room tone fluently.
- A response whose segments say `no_speech_prob` is high, or that carries no
  segments at all: refused after.

Differences from the reference code, deliberate:

- No `tempfile.NamedTemporaryFile(delete=False)`. The reference writes each
  recording to `/tmp` and never removes it, which leaves raw audio on the
  machine (AGENTS.md 「데이터와 보안」) and a private path in every log line.
  The WAV is built in memory with stdlib `wave` and handed to the SDK as bytes.
- `response_format="verbose_json"` and `temperature=0.0`. The reference takes
  `transcript.text` and nothing else, so it has no way to tell speech from
  silence and no basis for the confidence the domain model requires.
- `language` and `prompt` are sent. Pinning the language stops a Korean
  sentence containing `hammer` from being decoded as English; `prompt` biases
  spelling toward our own tool vocabulary (`lexicon.speech_prompt`).
- The API key is read from the environment variable *named* by a parameter, so
  neither the key nor the variable's value is ever a parameter value, a log
  line, or a bag record.
"""

import io
import os
import wave

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from rokey_p2_interfaces.msg import VoiceTranscript
from std_srvs.srv import Trigger

from rokey_p2_voice.lexicon import (
    labels_in_order,
    parse_aliases,
    resolve,
    speech_prompt,
    unknown_alias_labels,
)
from rokey_p2_voice.transcript import (
    confidence_from_segments,
    field,
    level_refusal,
    rms_dbfs,
    speech_refusal,
)

TRANSCRIPT_TOPIC = "/rokey/voice/transcript"
LISTEN_SERVICE = "~/listen"
SAMPLE_WIDTH_BYTES = 2


def transcript_qos() -> QoSProfile:
    """RELIABLE KeepLast(10) VOLATILE.

    RELIABLE because an utterance happens once — BEST_EFFORT would drop a
    command and leave the operator waiting on an arm that never moved.
    VOLATILE, not TRANSIENT_LOCAL: a late-joining intent node must not be handed
    a transcript from before it started. A command replayed out of its moment is
    worse than a missed one.
    """

    return QoSProfile(
        reliability=QoSReliabilityPolicy.RELIABLE,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=10,
        durability=QoSDurabilityPolicy.VOLATILE,
    )


class SttNode(Node):
    def __init__(self) -> None:
        super().__init__("stt_node")
        # Empty string means unset everywhere below. No default model name: the
        # provenance fields on VoiceTranscript have to describe what actually
        # produced the text, and a guessed default describes nothing.
        self.declare_parameter("stt_model", "")
        self.declare_parameter("stt_model_version", "")
        self.declare_parameter("api_key_env", "OPENAI_API_KEY")
        self.declare_parameter("language", "ko")
        self.declare_parameter("record_seconds", 5.0)
        self.declare_parameter("sample_rate", 16000)
        # "" = ALSA default. A digit string is a sounddevice index, anything
        # else is matched as a device name. The reference used the environment
        # variable VOICE_MIC_DEVICE for this; parameters are where this repo
        # keeps per-machine configuration.
        self.declare_parameter("input_device", "")
        self.declare_parameter("min_level_dbfs", -45.0)
        self.declare_parameter("max_no_speech_prob", 0.6)
        self.declare_parameter("max_prompt_chars", 200)
        # The detector's class names. Duplicated from detection_node because ROS
        # parameters are per-node; both read the same default.yaml, and an alias
        # aimed outside this list is reported at startup.
        self.declare_parameter("class_allowlist", [""])
        self.declare_parameter("aliases", [""])

        self._aliases: dict[str, str] = {}
        self._prompt = ""
        self._client = None

        alias_error = self._load_aliases()
        self._inert_reason = alias_error or self._startup_refusal()
        if self._inert_reason is None:
            self.get_logger().info(
                f"ready: {len(self._aliases)} aliases, "
                f"model={self.get_parameter('stt_model').value}"
            )
        else:
            self.get_logger().warn(f"inert: {self._inert_reason}")

        self._transcript_pub = self.create_publisher(
            VoiceTranscript, TRANSCRIPT_TOPIC, transcript_qos()
        )
        # Created even when inert. A missing service tells a caller nothing; a
        # service that answers `success=false` with a sentence tells them what
        # to fix (detection_node's `_refuse` makes the same trade).
        self.create_service(Trigger, LISTEN_SERVICE, self._on_listen)

    # -- startup -------------------------------------------------------------

    def _load_aliases(self) -> str | None:
        """Parse the alias table. Returns the reason the node is inert, or None."""

        entries = self.get_parameter("aliases").value or []
        try:
            self._aliases = parse_aliases([str(entry) for entry in entries])
        except ValueError as error:
            # Not a warning. A half-parsed lexicon resolves some tools and
            # silently stops resolving others, which reads as a model problem
            # rather than as a typo in a parameter file.
            return f"alias table is malformed: {error}"

        labels = [str(label) for label in (self.get_parameter("class_allowlist").value or [])]
        for label in unknown_alias_labels(self._aliases, labels):
            self.get_logger().warn(
                f"an alias resolves to {label!r}, which is not in class_allowlist; "
                "the vision stage can never return that object"
            )
        self._prompt = speech_prompt(
            self._aliases, max_chars=int(self.get_parameter("max_prompt_chars").value)
        )
        return None

    def _startup_refusal(self) -> str | None:
        """Why this node cannot transcribe, or None. Checked once, at init."""

        missing = [
            name
            for name in ("stt_model", "stt_model_version")
            if not str(self.get_parameter(name).value).strip()
        ]
        if missing:
            return (
                f"{' and '.join(missing)} unset; a transcript without provenance cannot be "
                "reproduced and will not be published"
            )
        key_env = str(self.get_parameter("api_key_env").value).strip()
        if not key_env:
            return "api_key_env is empty; no environment variable names the provider key"
        if not os.environ.get(key_env):
            # The variable's name, never its value.
            return f"environment variable {key_env} is unset or empty"
        if float(self.get_parameter("record_seconds").value) <= 0.0:
            return "record_seconds must be positive"
        if int(self.get_parameter("sample_rate").value) <= 0:
            return "sample_rate must be positive"
        return None

    # -- trigger -------------------------------------------------------------

    def _on_listen(self, request: Trigger.Request, response: Trigger.Response) -> Trigger.Response:
        """Record one utterance and publish it, or answer with why not.

        Serialized by rclpy's default callback group: a second call waits for
        the first to finish rather than opening the microphone twice.
        """

        del request  # Trigger carries no arguments
        if self._inert_reason is not None:
            return self._refuse(response, self._inert_reason)
        try:
            return self._capture_and_publish(response)
        except Exception as error:  # noqa: BLE001 - a failed capture must not kill the node
            return self._refuse(response, f"{type(error).__name__}: {error}")

    def _refuse(self, response: Trigger.Response, reason: str) -> Trigger.Response:
        """Every failure carries its reason; `success=false` is never bare.

        Written as two separate calls on purpose. A conditional logger — the
        `log = info if ok else error` shape — caches severity per call site in
        rclpy and killed `robot_control_node` on 09-07 (#380), on the failure
        path only, where no amount of successful testing would have found it.
        """

        self.get_logger().error(f"listen refused: {reason}")
        response.success = False
        response.message = reason
        return response

    def _capture_and_publish(self, response: Trigger.Response) -> Trigger.Response:
        sample_rate = int(self.get_parameter("sample_rate").value)
        seconds = float(self.get_parameter("record_seconds").value)
        # The utterance's own start, taken before the microphone opens. Like the
        # camera frame's stamp in detection_node, freshness downstream is
        # measured against when the person spoke, not when the provider replied.
        started = self.get_clock().now()

        pcm = self._record(seconds=seconds, sample_rate=sample_rate)
        level = rms_dbfs(pcm)
        quiet = level_refusal(
            level_dbfs=level,
            min_level_dbfs=float(self.get_parameter("min_level_dbfs").value),
        )
        if quiet is not None:
            return self._refuse(response, quiet)

        result = self._transcribe(self._wav_bytes(pcm, sample_rate))
        # `field` rather than getattr: the SDK returns an object in some
        # versions and a dict in others, and a missed read here would surface as
        # "empty text" — a refusal reason — hiding the parse problem behind a
        # plausible one.
        text = str(field(result, "text") or "")
        segments = list(field(result, "segments") or [])
        unusable = speech_refusal(
            text=text,
            segments=segments,
            max_no_speech_prob=float(self.get_parameter("max_no_speech_prob").value),
        )
        if unusable is not None:
            return self._refuse(response, unusable)
        confidence = confidence_from_segments(segments)
        if confidence is None:
            return self._refuse(
                response,
                "no segment reported avg_logprob; there is no measured confidence to publish "
                "and this node does not invent one",
            )

        message = VoiceTranscript()
        message.header.stamp = started.to_msg()
        message.transcript_id = f"stt-{message.header.stamp.sec}.{message.header.stamp.nanosec:09d}"
        message.text = text
        message.language = str(self.get_parameter("language").value)
        message.confidence = float(confidence)
        message.source_model = str(self.get_parameter("stt_model").value)
        message.model_version = str(self.get_parameter("stt_model_version").value)
        hits = resolve(text, self._aliases)
        message.lexicon_labels = list(labels_in_order(hits))
        # One surface per published label: the first mention of each.
        first: dict[str, str] = {}
        for hit in hits:
            first.setdefault(hit.label, hit.surface)
        message.lexicon_surfaces = [first[label] for label in message.lexicon_labels]
        self._transcript_pub.publish(message)

        self.get_logger().info(
            f"transcript {message.transcript_id} confidence={confidence:.3f} "
            f"level={level:.1f}dBFS labels={list(message.lexicon_labels)}"
        )
        response.success = True
        response.message = message.transcript_id
        return response

    # -- provider edges ------------------------------------------------------

    def _input_device(self) -> int | str | None:
        raw = str(self.get_parameter("input_device").value).strip()
        if not raw:
            return None
        return int(raw) if raw.isdigit() else raw

    def _record(self, *, seconds: float, sample_rate: int) -> bytes:
        """Block for `seconds` and return 16-bit mono PCM.

        `sounddevice` is a lazy import: CI has no audio stack, and this node has
        to be importable for the pure modules beside it to be worth testing.
        """

        import sounddevice

        frames = sounddevice.rec(
            int(seconds * sample_rate),
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
            device=self._input_device(),
        )
        sounddevice.wait()
        return frames.tobytes()

    @staticmethod
    def _wav_bytes(pcm: bytes, sample_rate: int) -> bytes:
        """Wrap PCM in a WAV container in memory. Nothing touches the disk."""

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(SAMPLE_WIDTH_BYTES)
            handle.setframerate(sample_rate)
            handle.writeframes(pcm)
        return buffer.getvalue()

    def _transcribe(self, wav: bytes):
        """One provider call. Raises; the caller turns the failure into a reason."""

        from openai import OpenAI

        if self._client is None:
            key_env = str(self.get_parameter("api_key_env").value).strip()
            self._client = OpenAI(api_key=os.environ[key_env])
        return self._client.audio.transcriptions.create(
            model=str(self.get_parameter("stt_model").value),
            file=("utterance.wav", wav, "audio/wav"),
            language=str(self.get_parameter("language").value),
            prompt=self._prompt,
            response_format="verbose_json",
            # 0.0 disables the temperature fallback that re-decodes a low
            # confidence window with sampling — the step that turns room tone
            # into a fluent sentence.
            temperature=0.0,
        )


def main() -> None:
    rclpy.init()
    node = SttNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

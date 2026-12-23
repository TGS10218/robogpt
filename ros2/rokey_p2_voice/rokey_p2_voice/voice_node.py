"""Voice command node skeleton.

Planned flow: wake word -> STT -> intent extraction -> deterministic policy
gate -> VoiceIntent publication. The STT/extractor providers must implement
the ports in rokey_p2.ports.speech and run through
rokey_p2.application.voice_pipeline.VoiceCommandPipeline so that the
allowlist policy — not the LLM — decides what is auto-accepted.

Until real providers are wired, the node publishes nothing.
"""

import rclpy
from rclpy.node import Node
from rokey_p2_interfaces.msg import VoiceIntent

INTENT_TOPIC = "/rokey/voice/intent"


class VoiceNode(Node):
    def __init__(self) -> None:
        super().__init__("voice_node")
        self.declare_parameter("wake_word", "")
        self.declare_parameter("language", "ko")
        self.declare_parameter("min_confidence", 0.75)

        self._intent_pub = self.create_publisher(VoiceIntent, INTENT_TOPIC, 10)
        self.get_logger().warn("voice providers are not wired yet; no intents will be published")
        # TODO(voice): open the microphone stream and run wake-word detection.
        # TODO(voice): build VoiceCommandPipeline with real SpeechToText and
        # IntentExtractor adapters, then publish only the policy-gated
        # VoiceIntent (status accepted/needs_review) — never the raw draft.


def main() -> None:
    rclpy.init()
    node = VoiceNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

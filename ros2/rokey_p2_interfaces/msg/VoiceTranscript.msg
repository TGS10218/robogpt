# One captured utterance after the STT stage, before any intent extraction.
# Mirrors rokey_p2.domain.voice.VoiceTranscript and adds the ROS-side fields it
# has no place for: the capture stamp and the deterministic lexicon hits.
#
# Only published when the utterance passed both gates in rokey_p2_voice's
# transcript.py, so an empty `text` never reaches this topic — a refusal is
# reported on the /stt_node/listen response and logged, not published as a
# blank command.

std_msgs/Header header
# transcript_id ties the intent stage's draft back to this utterance; the
# policy rejects a draft that cites any other one.
string transcript_id
string text
string language

# DERIVED, not reported by the provider. exp() of the duration-weighted mean
# avg_logprob over the response segments (rokey_p2_voice/transcript.py). Read it
# as "how sure the decoder was of its own tokens", never as a probability that
# the command was understood.
float32 confidence

string source_model
string model_version

# Deterministic alias hits, in first-mention order. lexicon_labels[i] is a
# canonical detector class name (class_allowlist) and lexicon_surfaces[i] is the
# normalized alias that produced it, so the two arrays always have the same
# length.
#
# SENTINEL: empty arrays mean "no alias in the table appeared in this text".
# They do NOT mean "no tool was mentioned" — paraphrases such as
# `못 내리찍는 거` are intentionally absent from the table and must still be
# resolved by the intent extractor. A consumer that treats empty as "nothing to
# pick up" will silently drop every described-by-function command.
string[] lexicon_labels
string[] lexicon_surfaces

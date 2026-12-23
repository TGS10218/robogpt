# Final voice intent after the deterministic policy gate.
# status mirrors rokey_p2.domain.models.DecisionStatus.
string STATUS_ACCEPTED="accepted"
string STATUS_NEEDS_REVIEW="needs_review"

std_msgs/Header header
string transcript_id
string transcript
string action
string[] slot_names
string[] slot_values
float32 confidence
string status

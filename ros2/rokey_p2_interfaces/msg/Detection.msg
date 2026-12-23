# One detection with a normalized (0~1) top-left bounding box.
# detection_id is unique within the parent DetectionArray and, when tracking is
# available, stable across frames. GetDetectionPose and GetGraspCandidates use
# the same identifier so two objects that share a label stay distinct.
# position is the camera-frame 3D point in meters and is valid only when
# has_position is true; publishers must not fill it with guessed values.
string detection_id
string label
float32 confidence
float32 x
float32 y
float32 width
float32 height
bool has_position
geometry_msgs/Point position

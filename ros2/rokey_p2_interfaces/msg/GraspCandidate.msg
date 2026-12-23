# One grasp hypothesis in header.frame_id (default: camera frame).
# pose is a quaternion pose only. Doosan posx/ZYZ conversion belongs in
# adapters/ros/robot.py, not this message. There is no approach_pose;
# PickAndPlaceUseCase derives pre-grasp from pose's approach axis.
# width is the required opening in meters for RG2 stroke checks, not
# Detection's normalized bounding-box width.
std_msgs/Header header
string detection_id
string label
geometry_msgs/Pose pose
float32 width
float32 quality
string strategy
string semantic_part
# Camera optical frame. Orthogonal projection of pose.position onto the
# support plane (not a scalar Z: optical +Z is depth, not gravity height).
# table=none → false and (0,0,0); that is not a refusal. Appended (I-28).
bool has_support_surface
geometry_msgs/Point support_surface_point

# Policy-gated robot command. Field names match
# rokey_p2.domain.robot.RobotCommand. KIND_* values match RobotCommandKind
# except HTTP-only gripper_open, which uses GripperCommand.srv MODE_OPEN and
# is never published on this topic. axis and distance are parameters for jog
# only; leave axis empty and distance 0.0 for other kinds. Do not encode
# extra motion as JSON.
string KIND_HOME="home"
string KIND_JOG="jog"
string KIND_STOP="stop"
string KIND_EMERGENCY_STOP="emergency_stop"

string AXIS_X="x"
string AXIS_Y="y"
string AXIS_Z="z"
string AXIS_RX="rx"
string AXIS_RY="ry"
string AXIS_RZ="rz"

string command_id
string kind
string axis
float32 distance
float32 speed_ratio 0.2

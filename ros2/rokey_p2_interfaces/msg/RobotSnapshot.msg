# Observed robot telemetry. has_tcp/has_joints/has_robot_state gate the values
# they precede, the same way Detection.has_position gates position. Adapters
# must map a false flag to domain None; array zeros are not a home pose and
# robot_state 0 is a real controller state (INITIALIZING), not "unknown".
# observed_at stamp 0 is not an observation time.
string link
string motion
# Controller state from system/get_robot_state (GetRobotState.srv numbering):
# 0 INITIALIZING · 1 STANDBY · 2 MOVING · 3 SAFE_OFF · 4 TEACHING · 5 SAFE_STOP
# 6 EMERGENCY_STOP · 7 HOMMING · 8 RECOVERY · 9 SAFE_STOP2 · 10 SAFE_OFF2
# 11-14 RESERVED · 15 NOT_READY. link/motion cannot express a servo that is off:
# on 09-06 and 09-07 a physical E-Stop left them reading connected/idle.
bool has_robot_state
int8 robot_state
bool has_tcp
float64[6] tcp_mm_deg
bool has_joints
float64[6] joints_deg
builtin_interfaces/Time observed_at
uint64 revision
string detail

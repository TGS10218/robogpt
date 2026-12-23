# Completion result for one RobotCommand. command_id correlates with the
# original command. success is equipment execution, not DDS delivery.
string command_id
bool success
string code
string detail
builtin_interfaces/Time completed_at

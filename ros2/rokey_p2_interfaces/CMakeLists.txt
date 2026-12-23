cmake_minimum_required(VERSION 3.8)
project(rokey_p2_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(builtin_interfaces REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/Detection.msg"
  "msg/DetectionArray.msg"
  "msg/VoiceIntent.msg"
  "msg/VoiceTranscript.msg"
  "msg/RobotCommand.msg"
  "msg/RobotCommandResult.msg"
  "msg/RobotSnapshot.msg"
  "msg/GraspCandidate.msg"
  "srv/GetDetectionPose.srv"
  "srv/GetGraspCandidates.srv"
  "srv/GripperCommand.srv"
  "srv/MoveLine.srv"
  "srv/MoveJoint.srv"
  "srv/ExecuteMotionStage.srv"
  DEPENDENCIES builtin_interfaces std_msgs geometry_msgs
)

ament_package()
